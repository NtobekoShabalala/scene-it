"""Line-fit voting shared by the audio and video paths.

A clip played at speed s from film time `start` has its matches on the line
    film_time = start + s × query_time.
Offset voting (Wang 2003) assumes s = 1 and votes on film_time − query_time.
Here the vote is repeated for every speed on a log-spaced grid: at speed s,
each match votes for the bin of film_time − s × query_time. Bins are scored
in adjacent pairs (k and k+1 together, counting distinct voters), because a
clip starts at an arbitrary time and its true offset splits between two
neighbouring bins. The winning pair's matches are then fitted by least
squares to refine speed and start, and refitted on the matches near that
line. See docs/notes.md (Line-fit voting).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Speed range searched. From purpose, not tuned: slow-downs to 0.8× up to the
# speed-ups common on social media (≤ 1.5×).
SPEED_MIN = 0.80
SPEED_MAX = 1.50

# Offset bin width: one video frame at media.VIDEO_FPS = 5.
OFFSET_BIN_S = 0.2

# Longest query clip in AGENTS.md's 3–30 s range.
MAX_CLIP_S = 30.0

# Ratio between neighbouring grid speeds. Derived, not tuned: halfway between
# grid speeds s and s·r the speed error is at most s·(r − 1)/2, so a clip of
# MAX_CLIP_S at SPEED_MAX drifts by at most one OFFSET_BIN_S over its length.
SPEED_STEP_RATIO = 1 + 2 * OFFSET_BIN_S / (MAX_CLIP_S * SPEED_MAX)

# Width of a scored bin pair (bins k and k + 1).
PAIR_WINDOW_S = 2 * OFFSET_BIN_S

# Refit: matches within this distance of the fitted line are refitted. One
# bin: the resolution the vote itself had.
REFIT_RESIDUAL_S = OFFSET_BIN_S

# Safety stop for the refit loop, not tuned. refits == MAX_REFITS means the
# cap stopped it before the match set stopped changing.
MAX_REFITS = 3

# How the reported line was obtained (LineVote.fit).
FIT_LINE = "fitted"          # least-squares line through the winning pair
FIT_FEW_TIMES = "few_times"  # fewer than 2 distinct query times: grid speed, bin offset
FIT_REJECTED = "rejected"    # first fit failed the drift or speed-range check: grid speed, bin offset
FIT_NONE = "none"            # no line at all (no matches)

# Distinct query times a least-squares line needs.
MIN_FIT_TIMES = 2

# Combined integer keys must stay well inside int64.
_KEY_LIMIT = 2**62


@dataclass(frozen=True)
class Matches:
    """Index hits as columns, one entry per hit.

    film_ids is sorted and unique, so a lower film_index means a lower
    film_id. voter_id makes counting distinct: video uses the query frame
    number, audio the index of the query hash.
    """

    film_ids: tuple[str, ...]
    film_index: np.ndarray    # int64, into film_ids
    query_time_s: np.ndarray  # float64
    film_time_s: np.ndarray   # float64
    voter_id: np.ndarray      # int64, >= 0

    def __post_init__(self) -> None:
        n = len(self.film_index)
        assert len(self.query_time_s) == len(self.film_time_s) == len(self.voter_id) == n
        assert list(self.film_ids) == sorted(set(self.film_ids)), "film_ids must be sorted, unique"
        if n:
            assert 0 <= self.film_index.min() and self.film_index.max() < len(self.film_ids)
            assert self.voter_id.min() >= 0

    def __len__(self) -> int:
        return len(self.film_index)


@dataclass(frozen=True)
class LineVote:
    """The winning line: film_time = start_s + speed × query_time."""

    film_id: str
    start_s: float
    speed: float
    votes: int   # distinct voters in the winning bin pair
    fit: str     # FIT_LINE, FIT_FEW_TIMES or FIT_REJECTED
    refits: int = 0  # refits whose match set changed (MAX_REFITS: cap reached)


def build_matches(film_names, query_time_s, film_time_s, voter_id) -> Matches:
    """Columns → Matches; film names are mapped to sorted integer indexes."""
    names = np.asarray(film_names, dtype=str)
    film_ids, film_index = np.unique(names, return_inverse=True)
    return Matches(
        film_ids=tuple(str(f) for f in film_ids),
        film_index=np.asarray(film_index, dtype=np.int64).reshape(-1),
        query_time_s=np.asarray(query_time_s, dtype=np.float64),
        film_time_s=np.asarray(film_time_s, dtype=np.float64),
        voter_id=np.asarray(voter_id, dtype=np.int64),
    )


# ---------------------------------------------------------------------------
# Speed grid
# ---------------------------------------------------------------------------


def grid_steps() -> list[int]:
    """Every integer k with SPEED_STEP_RATIO**k inside [SPEED_MIN, SPEED_MAX]."""
    log_ratio = math.log(SPEED_STEP_RATIO)
    k_low = math.ceil(math.log(SPEED_MIN) / log_ratio)
    k_high = math.floor(math.log(SPEED_MAX) / log_ratio)
    steps = list(range(k_low, k_high + 1))
    assert all(SPEED_MIN <= SPEED_STEP_RATIO**k <= SPEED_MAX for k in steps)
    assert 0 in steps, "the grid must contain speed 1.0 exactly"
    return steps


def speed_grid() -> list[float]:
    """Grid speeds 1.0 · SPEED_STEP_RATIO**k, ascending; 1.0 is on the grid."""
    return [SPEED_STEP_RATIO**k for k in grid_steps()]


# ---------------------------------------------------------------------------
# Voting
# ---------------------------------------------------------------------------


def offset_bins(matches: Matches, speed: float) -> np.ndarray:
    """Bin of film_time − speed × query_time for every match.

    Rounded, not floored: at speed 1.0 a video offset of exactly k frames
    lands in bin k even with float error.
    """
    offsets = matches.film_time_s - speed * matches.query_time_s
    return np.rint(offsets / OFFSET_BIN_S).astype(np.int64)


def _vote_at_speed(matches: Matches, speed: float) -> tuple[int, int, int]:
    """(votes, film index, first bin) of the best bin pair at one speed.

    Each match votes for the pair starting at its own bin and for the pair
    starting one bin lower; a pair's score is its number of distinct voters.
    Ties go to the lowest (film index, bin).
    """
    bins = offset_bins(matches, speed)
    pair_start = np.concatenate([bins, bins - 1])
    films = np.concatenate([matches.film_index, matches.film_index])
    voters = np.concatenate([matches.voter_id, matches.voter_id])

    shift = int(pair_start.min())
    width = int(pair_start.max()) - shift + 1
    voter_span = int(voters.max()) + 1
    assert len(matches.film_ids) * width * voter_span < _KEY_LIMIT
    pair_key = films * width + (pair_start - shift)
    distinct = np.unique(pair_key * voter_span + voters)
    keys, counts = np.unique(distinct // voter_span, return_counts=True)
    best = int(np.argmax(counts))  # first maximum = lowest key = lowest (film, bin)
    film, bin_offset = divmod(int(keys[best]), width)
    return int(counts[best]), film, bin_offset + shift


def _winner(matches: Matches) -> tuple[int, int, int, int]:
    """(votes, film index, grid step k, first bin) over all grid speeds.

    Tie-break: most votes, then lowest film_id, then speed nearest 1.0
    (smallest |k|), then lowest bin, then lower speed. Never row order.
    """
    candidates = []
    for k in grid_steps():
        votes, film, first_bin = _vote_at_speed(matches, SPEED_STEP_RATIO**k)
        candidates.append(((-votes, film, abs(k), first_bin, k), (votes, film, k, first_bin)))
    return min(candidates)[1]


def _distinct_voters(voters: np.ndarray) -> int:
    return len(np.unique(voters))


# ---------------------------------------------------------------------------
# Refinement
# ---------------------------------------------------------------------------


def _within_vote_window(slope: float, grid_speed: float, query_times: np.ndarray) -> bool:
    """From query time 0 to the last fitted match, the line drifts from the
    grid line by no more than the pair window the votes were counted in, so
    the start cannot move further than the vote allows."""
    return abs(slope - grid_speed) * float(query_times.max()) <= PAIR_WINDOW_S


def _within_speed_range(slope: float) -> bool:
    """The slope lies inside the searched range, widened by one grid step.

    The drift check protects the start, not the reported speed: two matches
    0.2 s apart can pass it with a slope far outside the range searched.
    """
    return SPEED_MIN / SPEED_STEP_RATIO <= slope <= SPEED_MAX * SPEED_STEP_RATIO


def _accepted(slope: float, grid_speed: float, query_times: np.ndarray) -> bool:
    return _within_vote_window(slope, grid_speed, query_times) and _within_speed_range(slope)


def _fit(matches: Matches, selected: np.ndarray) -> tuple[float, float, np.ndarray] | None:
    """(slope, intercept, query times) of the least-squares line through the
    selected matches; None with fewer than MIN_FIT_TIMES distinct query times.

    Sorted first, so the floating-point sums never depend on row order.
    """
    order = np.lexsort((matches.film_time_s[selected], matches.query_time_s[selected]))
    query_times = matches.query_time_s[selected][order]
    film_times = matches.film_time_s[selected][order]
    if len(np.unique(query_times)) < MIN_FIT_TIMES:
        return None
    slope, intercept = np.polyfit(query_times, film_times, 1)
    assert math.isfinite(slope) and math.isfinite(intercept), (slope, intercept)
    return float(slope), float(intercept), query_times


def _near_line(matches: Matches, film: int, start_s: float, speed: float) -> np.ndarray:
    """Mask of the film's matches within REFIT_RESIDUAL_S of the line."""
    predicted = start_s + speed * matches.query_time_s
    return (matches.film_index == film) & (
        np.abs(matches.film_time_s - predicted) <= REFIT_RESIDUAL_S
    )


def _first_fit(
    matches: Matches, film: int, grid_speed: float, first_bin: int
) -> tuple[float, float, str, np.ndarray]:
    """(start_s, speed, fit, fitted mask) from the winning pair's matches.

    Without an accepted fit the grid speed and the offset of the pair's
    bigger bin (the first on a tie) are reported.
    """
    bins = offset_bins(matches, grid_speed)
    in_film = matches.film_index == film
    in_first = in_film & (bins == first_bin)
    in_second = in_film & (bins == first_bin + 1)
    bigger = first_bin
    if _distinct_voters(matches.voter_id[in_second]) > _distinct_voters(matches.voter_id[in_first]):
        bigger = first_bin + 1
    in_pair = in_first | in_second

    fitted = _fit(matches, in_pair)
    if fitted is None:
        return bigger * OFFSET_BIN_S, grid_speed, FIT_FEW_TIMES, in_pair
    slope, intercept, query_times = fitted
    if not _accepted(slope, grid_speed, query_times):
        return bigger * OFFSET_BIN_S, grid_speed, FIT_REJECTED, in_pair
    assert slope > 0, slope
    return intercept, slope, FIT_LINE, in_pair


def _refit_loop(
    matches: Matches, film: int, grid_speed: float,
    start_s: float, speed: float, fitted_mask: np.ndarray,
) -> tuple[float, float, int]:
    """(start_s, speed, refits): refit on the film's matches near the line.

    Stops when the set of matches stops changing, when a refit fails a check
    (the last accepted line is kept), or after MAX_REFITS changing refits.
    Every refit is checked against the original grid speed.
    """
    refits = 0
    while refits < MAX_REFITS:
        near = _near_line(matches, film, start_s, speed)
        if np.array_equal(near, fitted_mask):
            break
        fitted = _fit(matches, near)
        if fitted is None or not _accepted(fitted[0], grid_speed, fitted[2]):
            break
        speed, start_s, _ = fitted
        assert speed > 0, speed
        fitted_mask = near
        refits += 1
    return start_s, speed, refits


def best_line(matches: Matches) -> LineVote | None:
    """The best (film, start, speed) line through the matches; None if none."""
    if len(matches) == 0:
        return None
    votes, film, k, first_bin = _winner(matches)
    grid_speed = SPEED_STEP_RATIO**k
    start_s, speed, fit, fitted_mask = _first_fit(matches, film, grid_speed, first_bin)
    refits = 0
    if fit == FIT_LINE:
        start_s, speed, refits = _refit_loop(
            matches, film, grid_speed, start_s, speed, fitted_mask
        )
    return LineVote(
        film_id=matches.film_ids[film],
        start_s=start_s,
        speed=speed,
        votes=votes,
        fit=fit,
        refits=refits,
    )


def count_tight_inliers(matches: Matches, line: LineVote, tolerance_s: float) -> int:
    """Distinct voters of line's film with a match within tolerance_s of the line."""
    film = matches.film_ids.index(line.film_id)
    predicted = line.start_s + line.speed * matches.query_time_s
    close = (matches.film_index == film) & (
        np.abs(matches.film_time_s - predicted) <= tolerance_s
    )
    return _distinct_voters(matches.voter_id[close])
