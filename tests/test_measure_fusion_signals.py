"""scripts/measure_fusion_signals.py: passes, signals, thresholds, output shape."""

import csv
import importlib.util
import math
from pathlib import Path

import pytest

from sceneit import evaluate

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "measure_fusion_signals.py"
_spec = importlib.util.spec_from_file_location("measure_fusion_signals", SCRIPT)
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)

P = mf.PassResult


# --- window consistency ----------------------------------------------------------


def test_window_consistency_mode_tolerances_and_tie():
    frames = [(0, (5,)), (1, (5, 6)), (2, (7,)), (3, (12,)), (3, (12,))]
    mode, voting, consistent = mf.window_consistency(frames)
    assert mode == 5 and voting == 4                 # frame 3 counted once
    assert consistent == (2, 2, 3, 3)                # W = 0, 1, 2, 4
    tie_mode, _, _ = mf.window_consistency([(0, (9,)), (1, (3,))])
    assert tie_mode == 3                             # tie goes to the lower window
    assert mf.window_consistency([]) == (None, 0, (0, 0, 0, 0))


# --- passes ----------------------------------------------------------------------------


def test_run_passes_in_catalogue_excludes_true_film_then_runner_up():
    seen = []
    def query(ex):
        seen.append(ex)
        return P(film=sorted({"a", "b", "c"} - ex)[0], start_s=0.0, confidence=0.1)
    p0, p1, p2 = mf.run_passes(query, "a", in_catalogue=True)
    assert seen == [frozenset(), frozenset({"a"}), frozenset({"a", "b"})]
    assert (p0.film, p1.film, p2.film) == ("a", "b", "c")


def test_run_passes_negative_excludes_its_winner_and_stops_without_a_film():
    seen = []
    def query(ex):
        seen.append(ex)
        return P(film=None if ex else "x", start_s=None, confidence=0.0)
    p0, p1, p2 = mf.run_passes(query, "neg", in_catalogue=False)
    assert seen == [frozenset(), frozenset({"x"})] and p2 == mf.EMPTY_PASS
    seen.clear()
    assert mf.run_passes(lambda ex: seen.append(ex) or mf.EMPTY_PASS, "neg", False)[1] == mf.EMPTY_PASS
    assert seen == [frozenset()]


# --- signals and thresholds -----------------------------------------------------------


def test_ratio_handles_a_zero_runner_up():
    assert mf.ratio(0.4, 0.1) == pytest.approx(4.0)
    assert math.isinf(mf.ratio(0.4, 0.0))
    assert mf.ratio(0.0, 0.0) == 0.0


def _row(group, outcome, in_catalogue, conf, runner, third=0.0, distortion="clean", path="c"):
    passes = (P("f", 0.0, conf), P("g", 0.0, runner), P("h", 0.0, third))
    return mf.GroupRow(path, "f", distortion, in_catalogue, group, outcome, passes)


def test_summarise_signal_threshold_is_the_highest_noise_and_recall_counts_all_positives():
    rows = [
        _row("audio", mf.OUTCOME_CORRECT, True, 0.50, 0.010, 0.002),
        _row("audio", mf.OUTCOME_CORRECT, True, 0.03, 0.020, 0.001),
        _row("audio", mf.OUTCOME_NONE, True, 0.00, 0.004, 0.001),     # positive, never recalled
        _row("audio", mf.OUTCOME_NEGATIVE, False, 0.025, 0.001),
    ]
    s = mf.summarise_signal(rows, "audio", "conf")
    assert s.noise_max == {mf.NOISE_NEGATIVE: 0.025, mf.NOISE_RUNNER_UP: 0.020}
    assert s.noise_n == {mf.NOISE_NEGATIVE: 1, mf.NOISE_RUNNER_UP: 3}
    assert s.threshold == 0.025 and s.lowest_correct == 0.03
    assert s.recall == evaluate.Proportion(2, 3)
    assert mf.gap_text(s) == "gap"
    r = mf.summarise_signal(rows, "audio", "ratio")
    # correct: 50, 1.5; noise: negative 25, runner-ups 5, 20, 4
    assert r.threshold == 25.0 and r.recall == evaluate.Proportion(1, 3)
    assert mf.gap_text(r) == "none"


def test_portrait_window_signals_use_hashable_frames():
    p = P("f", 0.0, 0.3, hashable=50, voting=20, mode=4, consistent=(10, 15, 18, 20))
    assert mf.signal_value("wc1", p, mf.EMPTY_PASS) == pytest.approx(0.3)
    assert math.isinf(mf.signal_value("wcratio0", p, mf.EMPTY_PASS))
    assert "wcratio4" in mf.signal_names(mf.PORTRAIT_GROUP)
    assert mf.signal_names(mf.AUDIO_GROUP) == ["conf", "ratio"]


# --- disagreements --------------------------------------------------------------------


def _q(path, film, in_cat, a_film, a_start, v_film, v_start, true_start="10.000"):
    """A row with the column names of evaluate.QUERY_CSV_COLUMNS."""
    return {"path": path, "film_id": film, "true_start": true_start,
            "distortion_type": "clean", "in_catalogue": in_cat,
            "audio_film": a_film, "audio_start_s": a_start, "audio_confidence": "0.5" if a_film else "",
            "video_film": v_film, "video_start_s": v_start, "video_confidence": "0.5" if v_film else ""}


def test_disagreement_fixture_uses_the_evaluate_csv_columns():
    assert set(_q("x", "a", "true", "", "", "", "")) <= set(evaluate.QUERY_CSV_COLUMNS)


def test_find_disagreements_and_who_was_right():
    records = [
        _q("agree.mp4", "a", "true", "a", "10.0", "a", "11.0"),
        _q("film.mp4", "a", "true", "a", "10.0", "b", "10.0"),
        _q("start.mp4", "a", "true", "a", "30.0", "a", "10.5"),
        _q("neg.mp4", "n", "false", "a", "1.0", "b", "9.0"),
        _q("one_path.mp4", "a", "true", "a", "10.0", "", ""),
    ]
    found = mf.find_disagreements(records)
    assert [(Path(d.path).stem, d.right) for d in found] == [
        ("film", "audio"), ("neg", "neither"), ("start", "video")]


# --- CSV and output shape ------------------------------------------------------------


def _rows():
    window = P("f", 1.0, 0.3, hashable=50, voting=20, mode=4, consistent=(10, 15, 18, 20))
    return [
        _row("audio", mf.OUTCOME_CORRECT, True, 0.5, 0.01),
        mf.GroupRow("p", "f", "crop916o", True, mf.PORTRAIT_GROUP, mf.OUTCOME_CORRECT,
                    (window, mf.EMPTY_PASS, mf.EMPTY_PASS)),
    ]


def test_csv_round_trip(tmp_path):
    out = tmp_path / "s_fusion_signals.csv"
    mf.write_rows(_rows(), out)
    assert mf.read_rows(out) == _rows()


def test_report_shape_and_empty_disagreements(tmp_path):
    queries = tmp_path / "q.csv"
    with queries.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(_q("x", "a", "true", "", "", "", "")))
        writer.writeheader()
    text = mf.report(_rows(), Path("reports/s_fusion_signals.csv"), queries, "dev", full=True)
    lines = text.splitlines()
    assert lines[0] == "fusion_signals: split=dev clips=2 group_rows=2"
    assert lines[1].startswith("outcomes[3]{group,correct,")
    assert any(l.startswith("signals[14]{group,signal,") for l in lines)
    assert any(l.startswith("by_distortion[") for l in lines)
    assert "disagreements: 0" in lines
    assert lines[-3] == "help[2]:"


def test_report_without_queries_csv_says_so():
    text = mf.report(_rows(), Path("s.csv"), None, "dev", full=False)
    assert "disagreements: n/a (no queries CSV)" in text.splitlines()


def test_main_error_on_a_wrong_csv(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    assert mf.main(["--from-csv", str(bad), "--disagreements", str(bad)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("error: ") and out[1] == "help[1]:"


def test_main_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as stop:
        mf.main(["--nope"])
    assert stop.value.code == 2
