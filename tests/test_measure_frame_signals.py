"""scripts/measure_frame_signals.py (step F0b): frame measures, pairs, output shape."""

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports measure_fusion_signals
_spec = importlib.util.spec_from_file_location("measure_frame_signals",
                                               SCRIPTS / "measure_frame_signals.py")
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)
f0 = mf.f0

FP = mf.FramePass


# --- per-frame measures --------------------------------------------------------------


def test_cluster_count_single_linkage_chains():
    a = 0
    b = a ^ 0b1111111111                 # 10 bits from a: joined
    c = b ^ (0b1111111111 << 10)         # 10 from b, 20 from a: joined through b
    far = (1 << 64) - 1                  # 64 bits from a
    assert mf.cluster_count([a, b, c], max_distance=10) == 1
    assert mf.cluster_count([a, c], max_distance=10) == 2
    assert mf.cluster_count([a, b, far], max_distance=10) == 2
    assert mf.cluster_count([]) == 0


def test_distinct_score():
    assert mf.distinct_score([1, 2, 4], hashable=10) == pytest.approx(0.175)
    assert mf.distinct_score([], hashable=0) == 0.0
    with pytest.raises(AssertionError):
        mf.distinct_score([0], hashable=5)


def test_grid_detail_flat_is_zero_and_texture_is_higher():
    flat = np.full((72, 40, 3), 128, np.uint8)
    checker = np.indices((72, 40)).sum(axis=0) // 4 % 2 * 255
    textured = np.repeat(checker[:, :, None], 3, axis=2).astype(np.uint8)
    assert mf.grid_detail(flat) == 0.0
    assert mf.grid_detail(textured) > 50


def test_floor_ratio():
    best, runner = FP("a", 0.0, 0.3), FP("b", 0.0, 0.1)
    assert mf.floor_ratio(best, runner, 0.2) == pytest.approx(3.0)
    assert mf.floor_ratio(best, runner, 0.5) == 0.0
    assert math.isinf(mf.floor_ratio(best, FP(None, None, 0.0), 0.2))


# --- pairs ------------------------------------------------------------------------------


def _n(label, a, b):
    return mf.NoiseSample(label, "x", a, b)


def test_pair_gap_finds_a_gap_neither_signal_has_alone():
    # Noise beats correct on a alone (0.9) and on b alone (0.8); together a > 0.1
    # and b > 0.1 shut both out and keep both correct matches.
    correct = [(0.5, 0.5), (0.6, 0.7)]
    noise = [_n("hi_a", 0.9, 0.1), _n("hi_b", 0.1, 0.8)]
    p = mf.pair_gap("a", "b", correct, noise, positives=3)
    assert (p.t_a, p.t_b) == (0.1, 0.1) and p.recalled == 2 and p.gap
    assert [s.label for s in p.setters_a] == ["hi_b"]
    assert [s.label for s in p.setters_b] == ["hi_a"]


def test_pair_gap_none_when_noise_dominates_on_both():
    correct = [(0.5, 0.5), (0.6, 0.7)]
    noise = [_n("top", 0.7, 0.8), _n("low", 0.2, 0.3)]
    p = mf.pair_gap("a", "b", correct, noise, positives=2)
    assert p.recalled == 0 and not p.gap


def test_pair_gap_without_noise_has_no_limits():
    p = mf.pair_gap("a", "b", [(0.1, 0.1)], [], positives=1)
    assert p.t_a == mf.NO_LIMIT and p.t_b == mf.NO_LIMIT and p.gap
    assert mf._setters(p.setters_a) == "none"


def _row(path, film, in_cat, group, outcome, p0, p1, p2=None):
    return mf.FrameRow(path, film, "crop916o", in_cat, group, outcome,
                       (p0, p1, p2 or mf.EMPTY_FRAME_PASS))


def _rows():
    g = f0.PORTRAIT_GROUP
    good = FP("f", 1.0, 0.5, 50, 20, 0.30, 0.20, 10, 40.0, 1.0, 1.0)
    weak = FP("x", 2.0, 0.2, 50, 10, 0.05, 0.01, 1, 20.0, 12.0, 3.0)
    return [
        _row("c1.mp4", "f", True, g, f0.OUTCOME_CORRECT, good, weak),
        _row("gertie_1.mp4", "gertie_the_dinosaur", False, g, f0.OUTCOME_NEGATIVE,
             FP("t", 0.0, 0.36, 50, 18, 0.18, 0.024, 1, 38.0, 15.0, 2.0), mf.EMPTY_FRAME_PASS),
        _row("cam_1.mp4", "caminandes_llamigos", False, g, f0.OUTCOME_NEGATIVE,
             FP("t", 0.0, 0.18, 50, 8, 0.10, 0.08, 6, 30.0, 2.0, 1.0), mf.EMPTY_FRAME_PASS),
    ]


def test_cross_film_fits_on_one_film_and_tests_the_other():
    rows = _rows()
    pair = mf.pair_gap("conf", "clusters", *mf.pair_inputs(rows, f0.PORTRAIT_GROUP,
                                                           "conf", "clusters"))
    lines = mf.cross_film(rows, f0.PORTRAIT_GROUP, pair)
    assert len(lines) == 2
    assert lines[0].split(",")[2] == "gertie_the_dinosaur"
    assert lines[0].split(",")[6] == "caminandes_llamigos"
    assert lines[1].split(",")[2] == "caminandes_llamigos"


def test_csv_round_trip(tmp_path):
    out = tmp_path / "x_f0b_signals.csv"
    mf.write_rows(_rows(), out)
    assert mf.read_rows(out) == _rows()


# --- report and errors ------------------------------------------------------------------


def _f0_rows():
    p = f0.PassResult("f", 1.0, 0.5)
    return [f0.GroupRow("c1.mp4", "f", "crop916o", True, f0.PORTRAIT_GROUP,
                        f0.OUTCOME_CORRECT, (p, f0.EMPTY_PASS, f0.EMPTY_PASS))]


def test_report_shape():
    lines = mf.report(_rows(), _f0_rows(), Path("r_f0b_signals.csv"), full=True).splitlines()
    assert lines[0] == "f0b_signals: clips=3 signals_csv=r_f0b_signals.csv"
    assert lines[1] == "p0_matches_f0: 1/3"
    n_signals = 2 * len(mf.FRAME_SIGNALS) + sum(len(v) for v in mf.RATIO_FLOORS.values())
    assert lines[2].startswith(f"signals[{n_signals}]{{group,signal,")
    assert any(l.startswith("best_pairs[2]{group,pair,") for l in lines)
    assert any(l.startswith("cross_film[4]{group,pair,fit_on,") for l in lines)
    assert any(l.startswith("pairs[30]{") for l in lines)
    assert lines[-2] == "help[1]:"


def test_report_with_no_rows_is_explicit():
    lines = mf.report([], [], Path("r.csv"), full=False).splitlines()
    assert lines[1] == "p0_matches_f0: 0/0"
    assert any(",n/a," in l for l in lines if l.startswith("  video_portrait,conf"))


def test_main_error_and_unknown_flag(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("a\n1\n")
    assert mf.main(["--f0-csv", str(bad), "--from-csv", str(bad)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("error: ") and out[1] == "help[1]:"
    with pytest.raises(SystemExit) as stop:
        mf.main(["--nope"])
    assert stop.value.code == 2


def test_montage_stacks_query_over_index():
    q = [np.zeros((72, 40, 3), np.uint8)] * 3
    assert mf.montage(q, q).shape == (144, 120, 3)


def test_no_limit_threshold_prints_none():
    assert mf._threshold(mf.NO_LIMIT) == "none"
    assert mf._threshold(0.25) == "0.2500"


def test_cluster_labels_match_cluster_count():
    a, b, far = 0, 0b1111111111, (1 << 64) - 1
    labels = mf.cluster_labels([a, b, far], max_distance=10)
    assert labels[0] == labels[1] != labels[2]
    assert mf.cluster_count([a, b, far], max_distance=10) == len(set(labels)) == 2
