"""scripts/measure_frame_confusion.py (Task 1a-frames): pure selection and frame measures."""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports its sibling scripts
_spec = importlib.util.spec_from_file_location("measure_frame_confusion",
                                               SCRIPTS / "measure_frame_confusion.py")
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)

from sceneit.video_fingerprint import frame_hashes, window_boxes  # noqa: E402

Pull = fc.Pull
C = fc.Candidate


def _textured(height=72, width=128, seed=1234):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)


# --- selection ---------------------------------------------------------------------


def test_top_with_ties_keeps_every_tie_at_last_place():
    pulls = [Pull(n, 1, "x", v, "top") for n, v in
             [("a", 0.15), ("b", 0.10), ("c", 0.08), ("d", 0.08), ("e", 0.07)]]
    assert [p.clip for p in fc.top_with_ties(pulls, 3)] == ["a", "b", "c", "d"]
    assert [p.clip for p in fc.top_with_ties(pulls, 1)] == ["a"]
    assert len(fc.top_with_ties(pulls[:2], 5)) == 2


def test_strongest_extra_picks_largest_pass_or_none():
    pulls = [Pull("a", 1, "x", 0.07, "top"), Pull("a", 2, "y", 0.04, "top")]
    got = fc.strongest_extra(pulls, "a")
    assert (got.pass_no, got.film, got.source) == (1, "x", "extra")
    assert fc.strongest_extra(pulls, "zzz") is None


def test_pair_montages_one_per_segment_per_direction():
    pulls = [Pull("f30_ogr", 1, "cosmos", 0.054, "pair"),
             Pull("f30_c", 1, "cosmos", 0.050, "pair"),      # same segment as f30_ogr
             Pull("f216_o", 2, "cosmos", 0.04, "pair"),
             Pull("f309_o", 2, "cosmos", 0.04, "pair"),
             Pull("c30_cs", 2, "felix", 0.025, "pair")]
    segment = {"f30_ogr": 30, "f30_c": 30, "f216_o": 216, "f309_o": 309, "c30_cs": 1}
    got = fc.pair_montages(pulls, segment.__getitem__, 2)
    assert [p.clip for p in got] == ["f30_ogr", "f216_o", "c30_cs"]


# --- per-frame measures -------------------------------------------------------------


def test_frame_look_flat_and_textured():
    flat = np.full((72, 40, 3), 200, np.uint8)
    look = fc.frame_look(flat)
    assert look.flat and look.detail == pytest.approx(0.0, abs=1e-3)
    assert look.brightness == pytest.approx(200.0, abs=0.5)
    assert frame_hashes(flat, with_windows=False) == []
    assert not fc.frame_look(_textured(72, 40)).flat


def test_best_candidate_on_line_first_then_hamming_then_frame():
    cands = [C(10, 1, 2, False), C(20, 1, 5, True), C(15, 2, 5, True)]
    assert fc.best_candidate(cands, voted=True) == C(15, 2, 5, True)
    assert fc.best_candidate(cands, voted=False) == C(10, 1, 2, False)
    assert fc.best_candidate([C(1, 1, 0, False)], voted=True) is None


def test_contributions_sum_to_other_films_score():
    other = {0: 0, 1: 3, 2: 1, 3: 9}
    voting = {0, 1, 2}
    got = fc.contributions(other, voting, hashable=4)
    assert got[3] == 0.0
    assert sum(got.values()) == pytest.approx(fc.f0c.other_films_score([0, 3, 1], 4))
    assert got[1] == pytest.approx(0.25 / 4)


def test_low_detail_share_strictly_below_cut():
    detail = {0: 1.0, 1: 5.0, 2: 9.0}
    contribution = {0: 0.3, 1: 0.1, 2: 0.0}
    assert fc.low_detail_share(detail, contribution, cut=5.0) == pytest.approx(0.75)
    assert fc.low_detail_share(detail, {0: 0.0, 1: 0.0, 2: 0.0}, cut=5.0) == 0.0


def test_weighted_mean():
    assert fc.weighted_mean({0: 10.0, 1: 20.0}, {0: 3.0, 1: 1.0}) == pytest.approx(12.5)
    assert fc.weighted_mean({0: 10.0}, {0: 0.0}) is None


def test_landing_held_still_vs_many_frames():
    still = fc.landing([7, 7, 7, 8], [0, 0, 1, 1])
    assert (still.voting, still.distinct_film_frames, still.film_frame_clusters) == (4, 2, 1)
    assert still.top_frame_share == pytest.approx(0.75)
    many = fc.landing([1, 2], [0, (1 << 64) - 1])
    assert (many.distinct_film_frames, many.film_frame_clusters) == (2, 2)
    assert fc.landing([], []) == fc.Landing(0, 0, 0.0, 0)


def test_montage_frames_top_by_contribution_ties_by_frame():
    contribution = {0: 0.0, 1: 0.2, 2: 0.5, 3: 0.2, 4: 0.1}
    assert fc.montage_frames(contribution, count=3) == [2, 1, 3]
    assert fc.montage_frames({0: 0.0}) == []


def test_extraction_hamming_zero_for_same_frame():
    frame = _textured()
    stored = dict(frame_hashes(frame, with_windows=True))
    window = len(window_boxes(128, 72)) // 2
    assert fc.extraction_hamming(frame, window, stored[window]) == 0
    assert fc.extraction_hamming(frame, window, stored[window] ^ 0b111) == 3


def test_window_brightness_reads_the_window_only():
    frame = np.zeros((72, 128, 3), np.uint8)
    frame[:, :40] = 180                      # window 1 is x0 = 0, 40 px wide
    assert fc.window_brightness(frame, 1) == pytest.approx(180.0, abs=0.5)
    last = len(window_boxes(128, 72))
    assert fc.window_brightness(frame, last) == pytest.approx(0.0)


def test_edge_counts_frames_and_passes():
    hammings = [[10, 8, 10], [0, 10], [], [6]]
    assert fc.edge_counts(hammings, edge=8) == (4, 6, 1, 3)
    assert fc.edge_counts([], edge=8) == (0, 0, 0, 0)


def test_dct_hashes_differ_by_even_counts():
    a = frame_hashes(_textured(seed=1), with_windows=False)[0][1]
    b = frame_hashes(_textured(seed=2), with_windows=False)[0][1]
    assert bin(a).count("1") == 32 and (a ^ b).bit_count() % 2 == 0


# --- command line ------------------------------------------------------------------


def test_refuses_test_split_inputs(capsys):
    code = fc.main(["--f0c-csv", "reports/x_test_queries.csv",
                    "--queries-csv", "reports/2026-11-29_2234_dev_queries.csv"])
    out = capsys.readouterr().out
    assert code == 1
    assert out.startswith("error: ") and "test split is spent" in out
    assert "help[1]:" in out
