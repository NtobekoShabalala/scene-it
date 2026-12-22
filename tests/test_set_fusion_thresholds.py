"""scripts/set_fusion_thresholds.py: highest valid noise × margin, written with its sources."""

import importlib.util
import sys
from pathlib import Path

import pytest

from sceneit.evaluate import ManifestRow, PathResult, QueryRecord

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("set_fusion_thresholds",
                                               SCRIPTS / "set_fusion_thresholds.py")
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)
f0c = st.f0c
LP = f0c.LinePass
EMPTY = f0c.EMPTY_LINE_PASS
AUDIO, LANDSCAPE, PORTRAIT = f0c.f0.AUDIO_GROUP, f0c.f0.LANDSCAPE_GROUP, f0c.f0.PORTRAIT_GROUP


def _p(conf, valid=True, other=None):
    return LP("x", 1.0, 1.0, conf, 10.0, 100.0, valid, 50, 0.0, other, other)


def _f0c_rows():
    return [
        f0c.LineRow("pos.mp4", "f", "clean", True, AUDIO, "correct", (_p(0.5), _p(0.0012), EMPTY)),
        f0c.LineRow("pos2.mp4", "f", "crop916o", True, PORTRAIT, "correct",
                    (_p(0.5, other=0.9), _p(0.2, other=0.1), EMPTY)),
        # an F0c negative is ignored: negatives come from the evaluate CSV
        f0c.LineRow("neg.mp4", "n", "clean", False, AUDIO, "negative", (_p(0.9), EMPTY, EMPTY)),
    ]


def _result(eligible=True, film="f", conf=None, valid=True, other=None):
    return PathResult(eligible, film, 1.0 if film else None, conf, 5.0,
                      line_valid=valid if film else None, other_films=other)


def _negative(name, audio, video, portrait):
    row = ManifestRow(Path(name), "n", 30.0, "crop916o" if portrait else "clean", False, "dev")
    return QueryRecord(row, audio, video, portrait)


def _records():
    return [
        _negative("a.mp4", _result(conf=0.001), _result(conf=0.03), False),
        # audio never saw this clip (no hashes): no audio sample
        _negative("b.mp4", _result(eligible=False, film=None), _result(conf=0.05), False),
        # an invalid line counts as 0 even though it scores highest
        _negative("c.mp4", _result(conf=0.002), _result(conf=0.9, valid=False, other=0.9), True),
        # portrait is judged by other_films, not confidence
        _negative("d.mp4", _result(film=None), _result(conf=0.8, other=0.15), True),
    ]


def test_negatives_scored_as_fusion_scores_them():
    audio = st.negative_samples(_records(), AUDIO)
    assert [(s.path, s.value) for s in audio] == [("a.mp4", 0.001), ("c.mp4", 0.002),
                                                  ("d.mp4", 0.0)]
    landscape = st.negative_samples(_records(), LANDSCAPE)
    assert [(s.path, s.value) for s in landscape] == [("a.mp4", 0.03), ("b.mp4", 0.05)]
    portrait = st.negative_samples(_records(), PORTRAIT)
    assert [(s.path, s.value) for s in portrait] == [("c.mp4", 0.0), ("d.mp4", 0.15)]


def test_runner_ups_only_from_in_catalogue_rows():
    samples = st.runner_up_samples(_f0c_rows(), AUDIO, "conf")
    assert [(s.path, s.value, s.sample) for s in samples] == [("pos.mp4", 0.0012, st.RUNNER_UP)]


def _clips(monkeypatch):
    """MS-1's wrong-film scores, one per clip, already past the image rule."""
    noise = [st.msr.Noise(0.2, "hidden_clip", "x", st.msr.HIDDEN_SET),
             st.msr.Noise(0.1, "outside_clip", "x", st.msr.NEGATIVE_DEV)]
    monkeypatch.setattr(st.msr, "passing_noise", lambda clips, rule: noise)
    return []


def test_added_up_portrait_noise_comes_from_ms1(monkeypatch):
    clips = _clips(monkeypatch)
    found = {f.prefix: f for f in st.all_noise_max(_records(), _f0c_rows(), clips)}
    top = found["PORTRAIT"]
    assert (top.value, top.clip, top.sample) == (0.2, "hidden_clip", st.ADDED_UP_HIDDEN)
    assert (top.threshold, top.n, top.n_negative) == (pytest.approx(0.3), 2, 1)


def test_the_result_does_not_depend_on_the_thresholds_in_use(monkeypatch):
    clips = _clips(monkeypatch)
    before = st.all_noise_max(_records(), _f0c_rows(), clips)
    silly = st.evaluate.fusion.Thresholds(audio=9.0, landscape=9.0, portrait=9.0)
    for module in (st.evaluate.fusion, st.msr.fusion):
        monkeypatch.setattr(module, "DEFAULT_THRESHOLDS", silly)
        monkeypatch.setattr(module, "ONE_LINE_THRESHOLDS", silly)
    monkeypatch.setattr(st.msr, "TODAY", silly)
    assert st.all_noise_max(_records(), _f0c_rows(), clips) == before


def test_highest_noise_over_both_sources():
    found = {f.prefix: f for f in st.one_line_noise_max(_records(), _f0c_rows())}
    assert (found["AUDIO"].value, found["AUDIO"].clip, found["AUDIO"].sample) == (
        0.002, "c.mp4", st.NEGATIVE)
    assert found["AUDIO"].threshold == pytest.approx(0.003)
    assert (found["AUDIO"].n, found["AUDIO"].n_negative) == (4, 3)
    assert (found["PORTRAIT_ONE_LINE"].value, found["PORTRAIT_ONE_LINE"].threshold) == (0.15, 0.225)
    assert (found["LANDSCAPE"].value, found["LANDSCAPE"].n) == (0.05, 2)


def test_tie_goes_to_first_path():
    samples = [st.NoiseSample(0.1, "b.mp4", st.NEGATIVE, "x"),
               st.NoiseSample(0.1, "a.mp4", st.RUNNER_UP, "y")]
    assert st.highest_noise(samples, "AUDIO", AUDIO, "conf", "CONFIDENCE").clip == "a.mp4"


def test_module_text_records_every_source_and_value(monkeypatch):
    found = st.all_noise_max(_records(), _f0c_rows(), _clips(monkeypatch))
    sources = st.Sources(Path("reports/q.csv"), Path("reports/x_f0c_signals.csv"),
                         ("reports/set",), ("reports/dev1", "reports/dev2"))
    text = st.module_text(found, sources, "2026-11-29")
    namespace = {}
    exec(text, namespace)
    assert namespace["QUERIES_CSV"] == "reports/q.csv"
    assert namespace["RUNNER_UP_CSV"] == "reports/x_f0c_signals.csv"
    assert namespace["MS1_DEV_STEMS"] == ("reports/dev1", "reports/dev2")
    assert namespace["PORTRAIT_ONE_LINE_OTHER_FILMS_THRESHOLD"] == 0.225
    assert namespace["PORTRAIT_OTHER_FILMS_THRESHOLD"] == pytest.approx(0.3)
    assert "--multiscene reports/set --dev reports/dev1 reports/dev2" in text
    assert "negative P0 of c.mp4" in text and "of which 3 negatives" in text


def test_refuses_without_the_csvs(tmp_path, capsys):
    assert st.main(["--queries-csv", str(tmp_path / "missing.csv"),
                    "--f0c-csv", str(tmp_path / "missing_f0c.csv"),
                    "--multiscene", str(tmp_path / "set"), "--dev", str(tmp_path / "dev"),
                    "--module", str(tmp_path / "m.py")]) == 1
    assert capsys.readouterr().out.startswith("error: ")
    assert not (tmp_path / "m.py").exists()


def test_committed_module_matches_its_source_csvs():
    """Reads the saved CSVs only; no clip is opened."""
    from sceneit import fusion_thresholds as ft
    sources = [Path(ft.QUERIES_CSV), Path(ft.RUNNER_UP_CSV),
               *(Path(s + st.ms.LINES_SUFFIX) for s in ft.MS1_MULTISCENE_STEMS + ft.MS1_DEV_STEMS)]
    for source in sources:
        if not source.exists():
            pytest.skip(f"{source} not present (reports/ is git-ignored)")
    records, _ = st.read_records(sources[0], st.evaluate.MANIFEST_PATH, csv_rows_only=False)
    clips = st.read_clips(ft.MS1_MULTISCENE_STEMS, ft.MS1_DEV_STEMS)
    for found in st.all_noise_max(records, f0c.read_rows(sources[1]), clips):
        assert getattr(ft, f"{found.prefix}_NOISE_MAX") == found.value
        assert getattr(ft, f"{found.prefix}_{found.suffix}_THRESHOLD") == found.threshold
