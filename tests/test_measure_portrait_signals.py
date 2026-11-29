"""scripts/measure_portrait_signals.py (Task 1b-measure): pure grouping, signals, overlap."""

import importlib.util
import sys
from pathlib import Path

import numpy as np

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports its sibling scripts
_spec = importlib.util.spec_from_file_location("measure_portrait_signals",
                                               SCRIPTS / "measure_portrait_signals.py")
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)

import measure_frame_confusion as fc  # noqa: E402
import measure_frame_signals as fb  # noqa: E402
import measure_fusion_signals as f0  # noqa: E402


def _signals(**values):
    base = {"voting_frames": 10, "film_frame_clusters": 5, "top_frame_share": 0.2,
            "min_hamming": 2, "wmean_hamming": 4.0, "wmean_brightness_gap": 5.0}
    base.update(values)
    return base


def _sample(group, segment=("a", 1.0), valid=True, q3=False, signals=None, clip="c"):
    return ps.Sample(clip, "crop916c", group != ps.NEGATIVE_P0, segment, 0, group, "f",
                     0.5, 0.3, valid, 50, 3, q3, signals if signals is not None else _signals())


# --- groups ------------------------------------------------------------------------


def test_pass_group_covers_every_outcome():
    assert ps.pass_group(True, 0, f0.OUTCOME_CORRECT, "f") == ps.RIGHT_P0
    assert ps.pass_group(True, 0, f0.OUTCOME_WRONG_PLACE, "f") == ps.WRONG_PLACE_P0
    assert ps.pass_group(True, 0, f0.OUTCOME_WRONG_FILM, "g") == ps.WRONG_FILM_P0
    assert ps.pass_group(True, 1, None, "g") == ps.RUNNER_P1
    assert ps.pass_group(True, 2, None, "g") == ps.RUNNER_P2
    assert ps.pass_group(False, 0, f0.OUTCOME_NEGATIVE, "g") == ps.NEGATIVE_P0
    assert ps.pass_group(False, 1, None, "g") == ps.NEGATIVE_P1
    assert ps.pass_group(True, 0, f0.OUTCOME_NONE, None) == ps.NO_FILM
    assert ps.pass_group(False, 1, None, None) == ps.NO_FILM


def test_judged_keeps_valid_lines_with_signals_only():
    samples = [_sample(ps.RUNNER_P1), _sample(ps.RUNNER_P1, valid=False),
               ps.Sample("x", "d", True, ("a", 1.0), 1, ps.RUNNER_P1, None, 0.0, None, None,
                         50, 3, False, None)]
    assert len(ps.judged(samples, ps.RUNNER_P1)) == 1
    assert ps.wrong_samples(samples + [_sample(ps.RIGHT_P0)]) == ps.judged(samples, ps.RUNNER_P1)


# --- signals -----------------------------------------------------------------------


def test_pass_signals_from_pass_frames():
    best = {0: fc.Candidate(10, 1, 8, True), 1: fc.Candidate(11, 1, 4, True),
            2: fc.Candidate(30, 2, 0, False)}
    pf = fc.PassFrames("c", 1, "wrong", "f", 0.5, 50, {0, 1}, best, {}, {},
                       {0: 0.03, 1: 0.01, 2: 0.0})
    summary = fc.PassSummary(pf, 0.0, 0.0, None, None, 12.5, fc.Landing(2, 2, 0.5, 1))
    got = ps.pass_signals(pf, summary)
    assert got["voting_frames"] == 2
    assert got["film_frame_clusters"] == 1
    assert got["top_frame_share"] == 0.5
    assert got["min_hamming"] == 4                       # non-voting frame 2 ignored
    assert abs(got["wmean_hamming"] - (8 * 3 + 4 * 1) / 4) < 1e-12
    assert got["wmean_brightness_gap"] == 12.5


# --- overlap -----------------------------------------------------------------------


def test_right_extreme_takes_value_nearest_wrong_side():
    assert ps.right_extreme([2, 6, 4], wrong_high=True) == 6
    assert ps.right_extreme([2, 6, 4], wrong_high=False) == 2
    assert ps.right_extreme([], wrong_high=True) is None


def test_overlap_counts_beyond_and_at_with_segments():
    wrong = [_sample(ps.RUNNER_P1, ("a", 1.0), signals=_signals(min_hamming=10)),
             _sample(ps.RUNNER_P2, ("a", 1.0), signals=_signals(min_hamming=10)),
             _sample(ps.NEGATIVE_P0, ("b", 2.0), signals=_signals(min_hamming=8)),
             _sample(ps.NEGATIVE_P1, ("c", 3.0), signals=_signals(min_hamming=6))]
    o = ps.overlap(wrong, "min_hamming", 8)
    assert (o.beyond.k, o.beyond.n) == (2, 4)
    assert (o.at.k, o.at.n) == (1, 4)
    assert (o.beyond_segments, o.segments) == (1, 3)


def test_overlap_low_side_signal_and_no_right_values():
    wrong = [_sample(ps.RUNNER_P1, signals=_signals(film_frame_clusters=1)),
             _sample(ps.RUNNER_P1, signals=_signals(film_frame_clusters=3))]
    o = ps.overlap(wrong, "film_frame_clusters", 2)
    assert (o.beyond.k, o.at.k) == (1, 0)
    empty = ps.overlap(wrong, "film_frame_clusters", None)
    assert (empty.beyond.n, empty.segments) == (0, 1)


def test_hit_count_over_primary_signals():
    right = [_sample(ps.RIGHT_P0, signals=_signals(film_frame_clusters=2, min_hamming=8,
                                                   wmean_brightness_gap=20.0))]
    extremes = ps.extremes_of(right)
    all_three = _sample(ps.RUNNER_P1, signals=_signals(film_frame_clusters=1, min_hamming=10,
                                                       wmean_brightness_gap=90.0))
    none = _sample(ps.RUNNER_P1, signals=_signals(film_frame_clusters=2, min_hamming=8,
                                                  wmean_brightness_gap=20.0))
    # top_frame_share and the other secondaries never count
    secondary = _sample(ps.RUNNER_P1, signals=_signals(film_frame_clusters=5, top_frame_share=1.0))
    assert ps.hit_count(all_three, extremes) == 3
    assert ps.hit_count(none, extremes) == 0
    assert ps.hit_count(secondary, extremes) == 0


# --- identity, CSV, refusal ----------------------------------------------------------


def test_csv_bool_and_validity():
    assert ps._csv_bool("") is None
    assert ps._csv_bool("true") is True
    assert ps._csv_bool("false") is False
    assert ps.same_validity(None, None) and not ps.same_validity(True, False)


def test_csv_row_shape_and_blank_signals():
    full = ps.csv_row(_sample(ps.RIGHT_P0))
    assert len(full) == len(ps.CSV_COLUMNS)
    assert full[ps.CSV_COLUMNS.index("min_hamming")] == "2"
    blank = ps.csv_row(ps.Sample("x", "d", True, ("a", 1.0), 2, ps.NO_FILM, None, 0.0, None,
                                 None, 50, 3, False, None))
    assert len(blank) == len(ps.CSV_COLUMNS)
    assert all(v == "" for v in blank[-len(ps.SIGNALS):])
    assert blank[ps.CSV_COLUMNS.index("pass")] == "P2"


def test_refuses_test_split_inputs(capsys):
    code = ps.main(["--queries-csv", "reports/x_test_queries.csv",
                    "--f0c-csv", "reports/f0c.csv"])
    assert code == 1
    assert capsys.readouterr().out.startswith("error:")


def test_iter_film_frames_in_order_and_stops_at_last_wanted(monkeypatch):
    decoded = []

    def fake_frames(_path):
        for number in range(100):
            decoded.append(number)
            yield np.full((2, 2, 3), number, np.uint8)

    monkeypatch.setattr(fb.media, "video_frames", fake_frames)
    monkeypatch.setattr(fb, "raw_film_path", lambda film: Path(film))
    got = list(fb.iter_film_frames("f", {7, 3, 12}))
    assert [n for n, _ in got] == [3, 7, 12]
    assert all(int(frame[0, 0, 0]) == n for n, frame in got)
    assert decoded[-1] == 12
    assert set(fb.decode_film_frames("f", {5})) == {5}
