"""Line-fit voting: speed grid, vote counting, tie-break, refinement, fallback."""

import math

import numpy as np
import pytest

from sceneit import voting as vt
from sceneit.config import DEFAULT_SEED

LINE_SPEED = 1.1
LINE_START_S = 42.0
LINE_FRAMES = 50          # query frames on the line, one every LINE_STEP_S
LINE_STEP_S = 0.2
NOISE_MATCHES = 200
NOISE_FILM_SECONDS = 600.0
SPEED_TOLERANCE = 0.005
START_TOLERANCE_S = 0.05


def _matches(rows):
    """rows of (film, query_time_s, film_time_s, voter) → Matches."""
    if not rows:
        return vt.build_matches([], [], [], [])
    return vt.build_matches(*zip(*rows))


def _line_rows(film, speed, start, frames=LINE_FRAMES):
    return [
        (film, q * LINE_STEP_S, start + speed * q * LINE_STEP_S, q) for q in range(frames)
    ]


def _noise_rows(film, seed=DEFAULT_SEED):
    rng = np.random.default_rng(seed)
    voters = rng.integers(0, LINE_FRAMES, NOISE_MATCHES)
    film_times = rng.uniform(0, NOISE_FILM_SECONDS, NOISE_MATCHES)
    return [(film, v * LINE_STEP_S, float(f), int(v)) for v, f in zip(voters, film_times)]


# --- grid -----------------------------------------------------------------------


def test_grid_is_anchored_at_one_and_inside_the_range():
    grid = vt.speed_grid()
    assert 1.0 in grid
    assert all(vt.SPEED_MIN <= s <= vt.SPEED_MAX for s in grid)
    assert grid == sorted(grid)


def test_grid_steps_by_the_derived_ratio_and_covers_the_range():
    grid = vt.speed_grid()
    assert all(b / a == pytest.approx(vt.SPEED_STEP_RATIO) for a, b in zip(grid, grid[1:]))
    assert grid[0] / vt.SPEED_STEP_RATIO < vt.SPEED_MIN
    assert grid[-1] * vt.SPEED_STEP_RATIO > vt.SPEED_MAX


def test_step_ratio_keeps_drift_within_one_bin():
    worst_speed_error = vt.SPEED_MAX * (vt.SPEED_STEP_RATIO - 1) / 2
    assert worst_speed_error * vt.MAX_CLIP_S == pytest.approx(vt.OFFSET_BIN_S)


# --- line recovery -------------------------------------------------------------


def test_recovers_speed_and_start_of_a_line_among_noise():
    matches = _matches(_line_rows("a", LINE_SPEED, LINE_START_S) + _noise_rows("b"))
    line = vt.best_line(matches)
    assert line.film_id == "a"
    assert line.speed == pytest.approx(LINE_SPEED, abs=SPEED_TOLERANCE)
    assert line.start_s == pytest.approx(LINE_START_S, abs=START_TOLERANCE_S)
    assert line.votes == LINE_FRAMES
    assert line.fit == vt.FIT_LINE


def test_speed_one_line_still_works():
    line = vt.best_line(_matches(_line_rows("a", 1.0, LINE_START_S) + _noise_rows("b")))
    assert line.film_id == "a"
    assert line.speed == pytest.approx(1.0, abs=SPEED_TOLERANCE)
    assert line.start_s == pytest.approx(LINE_START_S, abs=START_TOLERANCE_S)


def test_result_does_not_depend_on_match_order():
    rows = _line_rows("a", LINE_SPEED, LINE_START_S) + _noise_rows("b")
    shuffled = list(rows)
    np.random.default_rng(DEFAULT_SEED).shuffle(shuffled)
    assert vt.best_line(_matches(rows)) == vt.best_line(_matches(shuffled))


def test_tight_inliers_count_voters_on_the_line_only():
    matches = _matches(_line_rows("a", LINE_SPEED, LINE_START_S) + _noise_rows("b"))
    line = vt.best_line(matches)
    assert vt.count_tight_inliers(matches, line, tolerance_s=0.01) == LINE_FRAMES


# --- paired bins ----------------------------------------------------------------


def _at_offset(film, voters, offset_s):
    return [(film, v * LINE_STEP_S, v * LINE_STEP_S + offset_s, v) for v in voters]


def test_votes_split_across_neighbouring_bins_are_joined():
    rows = (
        _at_offset("a", [0, 2, 4], 10 * vt.OFFSET_BIN_S)
        + _at_offset("a", [1, 3], 11 * vt.OFFSET_BIN_S)
        + _at_offset("b", [0, 1, 2, 3], 50 * vt.OFFSET_BIN_S)
    )
    line = vt.best_line(_matches(rows))
    assert (line.film_id, line.votes) == ("a", 5)


def test_a_voter_in_both_bins_of_a_pair_counts_once():
    rows = (
        _at_offset("a", [0, 1], 10 * vt.OFFSET_BIN_S)
        + _at_offset("a", [0, 1], 11 * vt.OFFSET_BIN_S)
    )
    assert vt.best_line(_matches(rows)).votes == 2


# --- tie-break ------------------------------------------------------------------


def test_tie_break_more_votes_beats_lower_film_id():
    rows = _line_rows("a", 1.0, 10.0, frames=2) + _line_rows("b", 1.0, 10.0, frames=3)
    assert vt.best_line(_matches(rows)).film_id == "b"


def test_tie_break_equal_votes_go_to_lower_film_id():
    rows = _line_rows("b", 1.0, 10.0, frames=3) + _line_rows("a", 1.0, 20.0, frames=3)
    assert vt.best_line(_matches(rows)).film_id == "a"


def _two_point_line(speed, start, voters, span_s=vt.MAX_CLIP_S):
    return [("a", 0.0, start, voters[0]), ("a", span_s, start + speed * span_s, voters[1])]


def test_tie_break_equal_votes_go_to_speed_nearer_one():
    slower = vt.SPEED_STEP_RATIO**-10
    faster = vt.SPEED_STEP_RATIO**12
    rows = _two_point_line(faster, 200.0, (2, 3)) + _two_point_line(slower, 100.0, (0, 1))
    line = vt.best_line(_matches(rows))
    assert line.speed == pytest.approx(slower)
    assert line.start_s == pytest.approx(100.0)


def test_tie_break_equal_votes_and_speed_go_to_lower_offset():
    rows = _two_point_line(1.0, 100.0, (0, 1)) + _two_point_line(1.0, 50.0, (2, 3))
    line = vt.best_line(_matches(rows))
    assert line.start_s == pytest.approx(50.0)
    assert line.speed == pytest.approx(1.0)


# --- fallback and guard ---------------------------------------------------------


def test_no_matches_gives_none():
    assert vt.best_line(_matches([])) is None


def test_single_query_time_falls_back_to_grid_speed_and_bin_offset():
    line = vt.best_line(_matches([("a", 5.0, 50.0, 0)]))
    assert line.fit == vt.FIT_FEW_TIMES
    assert line.speed == 1.0  # every speed ties; nearest 1.0 wins
    assert line.start_s == pytest.approx(round(45.0 / vt.OFFSET_BIN_S) * vt.OFFSET_BIN_S)


def test_drift_check_boundary_is_the_pair_window_at_the_last_match():
    # q_max = 10 s: a slope off by PAIR_WINDOW_S / 10 drifts one pair window.
    query_times = np.array([0.0, 10.0])
    drift_per_s = vt.PAIR_WINDOW_S / 10.0
    assert vt._within_vote_window(1.0 + drift_per_s * 0.99, 1.0, query_times)
    assert not vt._within_vote_window(1.0 + drift_per_s * 1.01, 1.0, query_times)
    assert vt._within_vote_window(1.0 - drift_per_s * 0.99, 1.0, query_times)


def test_speed_range_check_allows_one_grid_step_beyond_the_range():
    assert vt._within_speed_range(vt.SPEED_MAX * vt.SPEED_STEP_RATIO)
    assert vt._within_speed_range(vt.SPEED_MIN / vt.SPEED_STEP_RATIO)
    assert not vt._within_speed_range(vt.SPEED_MAX * vt.SPEED_STEP_RATIO**2)


def test_close_matches_pass_the_drift_check_but_fail_the_speed_range():
    # Two matches 0.2 s apart, in one bin pair at every grid speed. Their
    # slope (1.75) moves the start by only 0.15 s over 0.2 s (drift check
    # passes), but 1.75 is outside the searched speeds, so the fit is rejected.
    rows = [("a", 0.0, 10.0, 0), ("a", 0.2, 10.35, 1)]
    query_times = np.array([0.0, 0.2])
    assert vt._within_vote_window(1.75, 1.0, query_times)
    assert not vt._within_speed_range(1.75)
    line = vt.best_line(_matches(rows))
    assert line.fit == vt.FIT_REJECTED
    assert line.speed == 1.0
    assert line.start_s == pytest.approx(10.0)


def test_far_apart_matches_at_opposite_pair_edges_fail_the_drift_check():
    # At speed 1.0 the offsets are 9.91 s and 10.28 s: bins 50 and 51, one
    # pair. Their slope (1.37) is in range, but over 10 s it drifts 3.7 s
    # from the grid line, far beyond the 0.4 s pair window.
    rows = [("a", 9.0, 18.91, 0), ("a", 10.0, 20.28, 1)]
    line = vt.best_line(_matches(rows))
    assert line.fit == vt.FIT_REJECTED
    assert line.speed == 1.0


# --- refit ----------------------------------------------------------------------


def _band_rows(speed, start, frames, neighbours=(-LINE_STEP_S, 0.0, LINE_STEP_S)):
    """Video-like matches: each query frame also matches the film frames next
    to the true one (near-duplicate neighbours)."""
    rows = []
    for q in range(frames):
        query_time = q * LINE_STEP_S
        film_frame_time = round((start + speed * query_time) / LINE_STEP_S) * LINE_STEP_S
        rows.extend(("a", query_time, film_frame_time + d, q) for d in neighbours)
    return rows


def _first_fit_of(matches):
    votes, film, k, first_bin = vt._winner(matches)
    return vt._first_fit(matches, film, vt.SPEED_STEP_RATIO**k, first_bin)


def test_refit_moves_a_band_biased_fit_towards_the_true_speed():
    matches = _matches(_band_rows(1.25, LINE_START_S, frames=40))
    _, first_speed, fit, _ = _first_fit_of(matches)
    line = vt.best_line(matches)
    assert fit == vt.FIT_LINE
    assert line.refits >= 1
    assert abs(line.speed - 1.25) < abs(first_speed - 1.25)


def test_refit_stops_at_the_cap():
    # This band keeps changing its match set on every refit.
    line = vt.best_line(_matches(_band_rows(1.25, LINE_START_S, frames=40)))
    assert line.refits == vt.MAX_REFITS
    assert line.fit == vt.FIT_LINE


def test_clean_line_converges_without_refits():
    line = vt.best_line(_matches(_line_rows("a", LINE_SPEED, LINE_START_S)))
    assert line.refits == 0


def test_rejected_refit_keeps_the_previous_line(monkeypatch):
    matches = _matches(_band_rows(1.25, LINE_START_S, frames=40))
    first_start, first_speed, _, _ = _first_fit_of(matches)
    calls = []

    def accept_first_fit_only(slope, grid_speed, query_times):
        calls.append(slope)
        return len(calls) == 1

    monkeypatch.setattr(vt, "_accepted", accept_first_fit_only)
    line = vt.best_line(matches)
    assert line.refits == 0
    assert (line.start_s, line.speed) == (first_start, first_speed)


def test_fit_inside_a_wide_tie_is_kept():
    # A short sped-up clip ties over many grid speeds; the fit inside that
    # span is accepted even far from the winning (nearest-1.0) grid speed.
    rows = _line_rows("a", 1.15, 5.0, frames=17)
    line = vt.best_line(_matches(rows))
    assert line.fit == vt.FIT_LINE
    assert line.speed == pytest.approx(1.15, abs=SPEED_TOLERANCE)
    assert math.isclose(line.start_s, 5.0, abs_tol=START_TOLERANCE_S)


def test_near_line_mask_keeps_the_film_within_tolerance():
    matches = vt.build_matches(["a", "a", "a", "b"], [0.0, 1.0, 2.0, 1.0],
                               [10.0, 11.3, 12.05, 11.0], [0, 1, 2, 1])
    line = vt.LineVote(film_id="a", start_s=10.0, speed=1.0, votes=2, fit=vt.FIT_LINE)
    assert vt.near_line_mask(matches, line, 0.2).tolist() == [True, False, True, False]
    assert vt.count_tight_inliers(matches, line, 0.2) == 2


@pytest.mark.parametrize("start, speed, clip_s, film_s, expected", [
    (-vt.OFFSET_BIN_S, 1.0, 10.0, 100.0, True),
    (-vt.OFFSET_BIN_S - 0.01, 1.0, 10.0, 100.0, False),
    (90.0 + vt.OFFSET_BIN_S, 1.0, 10.0, 100.0, True),
    (90.0, 1.25, 10.0, 100.0, False),
])
def test_line_inside_film_edges(start, speed, clip_s, film_s, expected):
    assert vt.line_inside_film(start, speed, clip_s, film_s) is expected


# --- can a line still have this many voters? ------------------------------------


def test_a_line_below_the_minimum_is_not_returned():
    matches = _matches(_line_rows("a", 1.0, 10.0, frames=6))
    assert vt.best_line(matches, 6) == vt.best_line(matches)
    assert vt.best_line(matches, 7) is None


def test_line_possible_says_no_only_when_it_is_sure():
    matches = _matches(_line_rows("a", LINE_SPEED, LINE_START_S) + _noise_rows("b"))
    assert vt.line_possible(matches, LINE_FRAMES, tolerance_s=0.008)
    assert not vt.line_possible(matches, 10 * LINE_FRAMES, tolerance_s=0.008)
    assert not vt.line_possible(_matches([]), 1, tolerance_s=0.008)


@pytest.mark.parametrize("speed", [vt.SPEED_MIN / vt.SPEED_STEP_RATIO + 1e-6, 0.8, 1.0, 1.0045,
                                   1.23456, 1.5, vt.SPEED_MAX * vt.SPEED_STEP_RATIO - 1e-6])
@pytest.mark.parametrize("start", [42.0, 42.05, 42.1, 42.13])
def test_a_true_line_is_always_possible(speed, start):
    """At any accepted speed and any place between the bins, for a 30 s clip."""
    frames = 150
    matches = _matches(_line_rows("a", speed, start, frames=frames))
    assert vt.line_possible(matches, frames, tolerance_s=0.008)
