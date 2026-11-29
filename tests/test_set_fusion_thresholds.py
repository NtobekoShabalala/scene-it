"""scripts/set_fusion_thresholds.py: highest valid noise × margin, written with its source."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("set_fusion_thresholds",
                                               SCRIPTS / "set_fusion_thresholds.py")
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)
f0c = st.f0c
LP = f0c.LinePass
EMPTY = f0c.EMPTY_LINE_PASS


def _p(conf, valid=True, other=None):
    return LP("x", 1.0, 1.0, conf, 10.0, 100.0, valid, 50, 0.0, other, other)


def _rows():
    a, p = f0c.f0.AUDIO_GROUP, f0c.f0.PORTRAIT_GROUP
    return [
        f0c.LineRow("neg.mp4", "n", "clean", False, a, "negative", (_p(0.001), EMPTY, EMPTY)),
        f0c.LineRow("pos.mp4", "f", "clean", True, a, "correct", (_p(0.5), _p(0.0012), EMPTY)),
        # an invalid line is rejected (counts as 0), even though it scores highest
        f0c.LineRow("bad.mp4", "n", "crop916o", False, p, "negative",
                    (_p(0.36, valid=False, other=0.9), EMPTY, EMPTY)),
        f0c.LineRow("ok.mp4", "n", "crop916o", False, p, "negative",
                    (_p(0.2, other=0.15), EMPTY, EMPTY)),
    ]


def test_highest_noise_uses_runner_ups_and_rejects_invalid_lines():
    audio = st.highest_noise(_rows(), "AUDIO", f0c.f0.AUDIO_GROUP, "conf", "CONFIDENCE")
    assert (audio.value, audio.clip, audio.sample, audio.n) == (0.0012, "pos.mp4", "runner-up P1", 2)
    assert audio.threshold == pytest.approx(0.0018)
    portrait = st.highest_noise(_rows(), "PORTRAIT", f0c.f0.PORTRAIT_GROUP, "other_films",
                                "OTHER_FILMS")
    assert (portrait.value, portrait.clip) == (0.15, "ok.mp4")
    assert portrait.threshold == 0.225


def test_module_text_records_source_and_values(tmp_path):
    found = [st.highest_noise(_rows(), "AUDIO", f0c.f0.AUDIO_GROUP, "conf", "CONFIDENCE")]
    text = st.module_text(found, Path("reports/x_f0c_signals.csv"), "2026-11-29")
    namespace = {}
    exec(text, namespace)
    assert namespace["SOURCE_CSV"] == "reports/x_f0c_signals.csv"
    assert namespace["AUDIO_CONFIDENCE_THRESHOLD"] == 0.0018
    assert "runner-up P1 of pos.mp4" in text


def test_refuses_without_the_csv(tmp_path, capsys):
    assert st.main(["--f0c-csv", str(tmp_path / "missing.csv"),
                    "--module", str(tmp_path / "m.py")]) == 1
    assert capsys.readouterr().out.startswith("error: ")
    assert not (tmp_path / "m.py").exists()


def test_committed_module_matches_its_source_csv():
    from sceneit import fusion_thresholds as ft
    source = Path(ft.SOURCE_CSV)
    if not source.exists():
        pytest.skip(f"{source} not present (reports/ is git-ignored); "
                    "run scripts/measure_line_signals.py to recreate it")
    for found in st.all_noise_max(f0c.read_rows(source)):
        assert getattr(ft, f"{found.prefix}_NOISE_MAX") == found.value
        assert getattr(ft, f"{found.prefix}_{found.suffix}_THRESHOLD") == found.threshold
