"""scripts/measure_line_signals.py (step F0c): other-film weights, line validity, report."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports its sibling scripts
_spec = importlib.util.spec_from_file_location("measure_line_signals",
                                               SCRIPTS / "measure_line_signals.py")
ml = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ml)
f0 = ml.f0

LP = ml.LinePass


# --- measures --------------------------------------------------------------------------


def test_other_films_self_matches_cost_nothing():
    # Three voting frames: none, one and three matches in other films.
    assert ml.other_films_score([0, 1, 3], hashable=10) == pytest.approx((1 + 0.5 + 0.25) / 10)
    assert ml.other_films_score([], hashable=0) == 0.0


def test_clustered_score_counts_each_cluster_once_at_its_best_weight():
    # Frames 0-2 are one held image (label 7), frame 3 its own cluster.
    score = ml.clustered_score([4, 0, 9, 1], [7, 7, 7, 3], hashable=10)
    assert score == pytest.approx((1.0 + 0.5) / 10)
    with pytest.raises(AssertionError):
        ml.clustered_score([1], [1, 2], hashable=10)


@pytest.mark.parametrize("start, speed, clip_s, film_s, expected", [
    (-0.2, 1.0, 10.0, 100.0, True),       # one bin early: allowed
    (-0.21, 1.0, 10.0, 100.0, False),
    (90.2, 1.0, 10.0, 100.0, True),       # ends one bin after the film
    (90.0, 1.25, 10.0, 100.0, False),     # sped-up clip runs past the end
    (-2.38, 0.80, 10.0, 734.25, False),   # gertie_706.9s → tears_of_steel
])
def test_line_valid_edges(start, speed, clip_s, film_s, expected):
    assert ml.line_valid(start, speed, clip_s, film_s) is expected


def test_margin_threshold():
    assert ml.margin_threshold(0.2) == pytest.approx(0.3)


def test_signal_value_valid_mode_rejects_invalid_lines():
    bad = LP("t", -2.4, 0.8, 0.36, 10.0, 734.0, False, 50, 0.02, 0.12, 0.01)
    assert ml.signal_value("conf", bad, "raw") == 0.36
    assert ml.signal_value("conf", bad, "valid") == 0.0
    assert ml.signal_value("other_films", ml.EMPTY_LINE_PASS, "raw") == 0.0


# --- report helpers -----------------------------------------------------------------------


def _p(conf, valid=True, other=None):
    other = conf if other is None else other
    return LP("x", 1.0, 1.0, conf, 10.0, 100.0, valid, 50, conf, other, other)


def _rows():
    g = f0.PORTRAIT_GROUP
    empty = ml.EMPTY_LINE_PASS
    return [
        ml.LineRow("c1.mp4", "f", "crop916o", True, g, f0.OUTCOME_CORRECT, (_p(0.5), _p(0.05), empty)),
        ml.LineRow("c2.mp4", "f", "crop916o+grade+resound", True, g, f0.OUTCOME_CORRECT,
                   (_p(0.25), _p(0.04), empty)),
        ml.LineRow("gertie_1.mp4", "gertie_the_dinosaur", "crop916o", False, g, f0.OUTCOME_NEGATIVE,
                   (_p(0.36, valid=False), empty, empty)),
        ml.LineRow("cam_1.mp4", "caminandes_llamigos", "crop916o", False, g, f0.OUTCOME_NEGATIVE,
                   (_p(0.18), empty, empty)),
    ]


def test_single_cross_film_fits_on_one_film():
    lines = ml.single_cross_film(_rows(), f0.PORTRAIT_GROUP, "conf", "raw")
    gertie_fit, cam_fit = (line.split(",") for line in lines)
    assert gertie_fit[3:5] == ["gertie_the_dinosaur", "0.3600"]
    assert gertie_fit[-1].startswith("0.000[")             # caminandes 0.18 stays out
    assert cam_fit[3:5] == ["caminandes_llamigos", "0.1800"]
    assert cam_fit[-1].startswith("1.000[")                # gertie 0.36 gets through
    assert not ml.holds_both_ways(lines)


def test_validity_table_counts_invalid_noise():
    lines = ml.validity_table(_rows())
    portrait = [l for l in lines if l.startswith("  video_portrait,")][0]
    assert portrait.split(",")[2].startswith("0.500[")     # 1 of 2 negatives invalid
    assert lines[-1] == "invalid_correct[0]{group,clip,start_s,speed,clip_s,film_s}:"


def test_fallback_threshold_is_margin_over_noise():
    lines = ml.fallback_table(_rows(), "conf", "raw")
    # highest noise 0.36 → threshold 0.54: no correct match passes.
    assert all(",0.5400," in l for l in lines)
    assert lines[-1].endswith("0.000[0.000-0.658] n=2")
    valid = ml.fallback_table(_rows(), "conf", "valid")
    # gertie is rejected: highest noise 0.18 → threshold 0.27; c1 (0.5) passes, c2 (0.25) not.
    assert valid[-1].split(",")[3] == "0.2700"
    assert valid[-1].endswith("0.500[0.095-0.905] n=2")


def test_csv_round_trip(tmp_path):
    out = tmp_path / "x_f0c_signals.csv"
    ml.write_rows(_rows(), out)
    assert ml.read_rows(out) == _rows()


def test_report_shape_and_errors(tmp_path, capsys):
    text = ml.report(_rows(), [], Path("r_f0c_signals.csv"), full=True)
    lines = text.splitlines()
    assert lines[0] == "f0c_signals: group_rows=4 signals_csv=r_f0c_signals.csv"
    assert lines[1] == "p0_matches_f0: 0/4"
    assert lines[2].startswith("line_invalid[3]{group,correct,negatives,runner_ups}:")
    assert any(l.startswith("signals[16]{group,mode,signal,") for l in lines)
    assert any(l.startswith("cross_film_single[8]{") for l in lines)
    assert any(l.startswith("portrait_gap_holds_across_films: ") for l in lines)
    assert lines[-2] == "help[1]:"
    bad = tmp_path / "bad.csv"
    bad.write_text("a\n1\n")
    assert ml.main(["--f0-csv", str(bad), "--from-csv", str(bad)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("error: ") and out[1] == "help[1]:"
    with pytest.raises(SystemExit) as stop:
        ml.main(["--nope"])
    assert stop.value.code == 2


def test_report_with_no_rows():
    text = ml.report([], [], Path("r.csv"), full=False)
    assert "p0_matches_f0: 0/0" in text.splitlines()
