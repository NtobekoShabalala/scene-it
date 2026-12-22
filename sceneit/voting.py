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

Counting distinct voters needs a sort, so only bin pairs that could still
win are counted exactly: a pair's raw match count is never below its
distinct-voter count, so a pair whose raw count is below the best exact
count found so far can neither win nor tie, and is skipped.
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

# Most (film, bin) cells one raw-count array may have: 2**22 int64 cells are
# 32 MB, a memory cap for the 8 GB machine, not tuned. A speed whose cells
# exceed it is counted exactly over every pair instead (slower, same result).
# Today's dev index needs about 10 films × 36 000 bins = 360 000 cells.
MAX_COUNT_CELLS = 2**22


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


def _speed_order() -> list[int]:
    """Grid steps by (|k|, k): 0, −1, 1, −2, 2, … Speed 1.0 first, because
    it usually holds the winner and so raises the best count early. The
    order only affects speed, never the result."""
    return sorted(grid_steps(), key=lambda k: (abs(k), k))


def _cell_layout(bins: np.ndarray) -> tuple[int, int]:
    """(shift, width) for cells film × width + (bin − shift).

    shift = lowest bin − 1, so the lowest pair start (a match's bin − 1) is
    cell 0. The top cell of each film row stays empty, so pair (k, k + 1)
    never reaches into the next film.
    """
    shift = int(bins.min()) - 1
    width = int(bins.max()) - shift + 2
    return shift, width


def _raw_pair_counts(film_index: np.ndarray, cells_in_film: np.ndarray,
                     n_films: int, width: int) -> np.ndarray:
    """Raw matches per bin pair, shape (n_films, width).

    [f, p] counts film f's matches in cells p and p + 1; the last column is
    always 0. Every distinct voter has at least one match, so this is never
    below the pair's distinct-voter count.
    """
    assert cells_in_film.min() >= 1 and cells_in_film.max() <= width - 2
    raw = np.bincount(film_index * width + cells_in_film, minlength=n_films * width)
    raw = raw.reshape(n_films, width)
    pairs = np.zeros_like(raw)
    pairs[:, :-1] = raw[:, :-1] + raw[:, 1:]
    return pairs


def _exact_best_pair(film_index: np.ndarray, cells_in_film: np.ndarray, voters: np.ndarray,
                     n_films: int, width: int,
                     candidates: np.ndarray | None = None) -> tuple[int, int, int] | None:
    """(distinct voters, film, cell) of the best pair among candidates.

    Each match votes for the pair starting at its own cell and for the one
    starting a cell lower; a pair's score is its number of distinct voters.
    candidates is a boolean (n_films, width) mask; None means every pair.
    Ties go to the lowest (film, cell). None when no candidate has a vote.
    """
    pair_cell = np.concatenate([cells_in_film, cells_in_film - 1])
    films = np.concatenate([film_index, film_index])
    pair_voters = np.concatenate([voters, voters])
    if candidates is not None:
        keep = candidates[films, pair_cell]
        pair_cell, films, pair_voters = pair_cell[keep], films[keep], pair_voters[keep]
    if len(pair_cell) == 0:
        return None
    voter_span = int(pair_voters.max()) + 1
    assert n_films * width * voter_span < _KEY_LIMIT
    pair_key = films * width + pair_cell
    distinct = np.unique(pair_key * voter_span + pair_voters)
    keys, counts = np.unique(distinct // voter_span, return_counts=True)
    best = int(np.argmax(counts))  # first maximum = lowest key = lowest (film, cell)
    film, cell = divmod(int(keys[best]), width)
    return int(counts[best]), film, cell


def _pruned_best_pair(film_index: np.ndarray, cells_in_film: np.ndarray, voters: np.ndarray,
                      n_films: int, width: int, best_votes: int) -> tuple[int, int, int] | None:
    """_exact_best_pair over only the pairs whose raw count reaches the bar.

    The bar is best_votes, lifted to the exact count of the pair with the
    most raw matches. >=, not >: tied pairs need exact counts for the
    tie-break.
    """
    pairs = _raw_pair_counts(film_index, cells_in_film, n_films, width)
    if pairs.max() < best_votes:
        return None
    args = (film_index, cells_in_film, voters, n_films, width)
    top = np.zeros(pairs.shape, dtype=bool)
    top[np.unravel_index(int(np.argmax(pairs)), pairs.shape)] = True
    top_votes = _exact_best_pair(*args, top)[0]
    return _exact_best_pair(*args, pairs >= max(best_votes, top_votes))


def _best_at_speed(matches: Matches, k: int, best_votes: int) -> tuple[int, int, int] | None:
    """best_pair_at_slope at grid step k."""
    return best_pair_at_slope(matches, SPEED_STEP_RATIO**k, best_votes)


def best_pair_at_slope(matches: Matches, speed: float,
                       best_votes: int = 0) -> tuple[int, int, int] | None:
    """(votes, film index, first bin) of the best bin pair at one fixed slope.

    Ties go to the lowest (film, bin). None when there are no matches.
    Exact whenever this speed holds a pair with at least best_votes distinct
    voters. Otherwise it may return a lower pair or None: such a speed cannot
    win. best_votes = 0 is always exact.
    """
    if len(matches) == 0:
        return None
    bins = offset_bins(matches, speed)
    shift, width = _cell_layout(bins)
    n_films = len(matches.film_ids)
    args = (matches.film_index, bins - shift, matches.voter_id, n_films, width)
    if n_films * width > MAX_COUNT_CELLS:
        best = _exact_best_pair(*args)
    else:
        best = _pruned_best_pair(*args, best_votes)
    if best is None:
        return None
    votes, film, cell = best
    return votes, film, cell + shift


def _winner(matches: Matches, min_votes: int = 0) -> tuple[int, int, int, int] | None:
    """(votes, film index, grid step k, first bin) over all grid speeds.

    Tie-break: most votes, then lowest film_id, then speed nearest 1.0
    (smallest |k|), then lowest bin, then lower speed. Never row order.
    The best count so far is shared across speeds to skip pairs that cannot
    win; the choice is the min of the same key, whatever the speed order.
    None when no pair has min_votes distinct voters.
    """
    candidates = []
    best_votes = min_votes
    for k in _speed_order():
        best = _best_at_speed(matches, k, best_votes)
        if best is None:
            continue
        votes, film, first_bin = best
        best_votes = max(best_votes, votes)
        if votes >= min_votes:
            candidates.append(((-votes, film, abs(k), first_bin, k), (votes, film, k, first_bin)))
    return min(candidates)[1] if candidates else None


# ---------------------------------------------------------------------------
# Can any line still have this many voters?
# ---------------------------------------------------------------------------


def _widest_slope_gap(k: int, steps: list[int]) -> float:
    """The furthest an accepted slope can be from grid step k while k is the
    nearest one: half a step inside the grid, and at its ends up to the limit
    of _within_speed_range."""
    speed = SPEED_STEP_RATIO**k
    above = (SPEED_MAX * SPEED_STEP_RATIO - speed if k == steps[-1]
             else (SPEED_STEP_RATIO**(k + 1) - speed) / 2)
    below = (speed - SPEED_MIN / SPEED_STEP_RATIO if k == steps[0]
             else (speed - SPEED_STEP_RATIO**(k - 1)) / 2)
    return max(above, below)


def _pairs_covering(width_s: float) -> int:
    """Bin pairs that hold every offset of a stretch width_s wide, wherever it
    starts: it touches at most floor(width / bin) + 2 bins."""
    return math.ceil((math.floor(width_s / OFFSET_BIN_S) + 2) / 2)


def line_possible(matches: Matches, voters: int, tolerance_s: float) -> bool:
    """False only if no line best_line can return, now or once more voters are
    removed, has `voters` distinct voters within tolerance_s of it.

    Why it is safe: seen from the nearest grid speed, the matches of such a
    line lie in a stretch of offsets no wider than 2 × tolerance_s + slope gap
    × the clip's span of query times. A few bin pairs cover that stretch, so
    one of them holds at least voters ÷ pairs. If no pair does, no line does.
    """
    assert voters >= 1, voters
    if len(matches) == 0:
        return False
    span_s = float(matches.query_time_s.max() - matches.query_time_s.min())
    steps = grid_steps()
    for k in _speed_order():
        pairs = _pairs_covering(2 * tolerance_s + _widest_slope_gap(k, steps) * span_s)
        needed = math.ceil(voters / pairs)
        best = _best_at_speed(matches, k, needed)
        if best is not None and best[0] >= needed:
            return True
    return False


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


def best_line(matches: Matches, min_votes: int = 0) -> LineVote | None:
    """The best (film, start, speed) line through the matches; None if none, or
    if no line has min_votes votes."""
    winner = _winner(matches, min_votes) if len(matches) else None
    if winner is None:
        return None
    votes, film, k, first_bin = winner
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


def near_line_mask(matches: Matches, line: LineVote, tolerance_s: float) -> np.ndarray:
    """Mask of line's film's matches within tolerance_s of the line."""
    film = matches.film_ids.index(line.film_id)
    predicted = line.start_s + line.speed * matches.query_time_s
    return (matches.film_index == film) & (
        np.abs(matches.film_time_s - predicted) <= tolerance_s
    )


def line_inside_film(start_s: float, speed: float, clip_s: float, film_s: float,
                     tolerance_s: float = OFFSET_BIN_S) -> bool:
    """True when the line film_time = start + speed × t keeps the whole clip
    (t from 0 to clip_s) inside the film, within tolerance_s at either end.

    One offset bin of tolerance: the resolution the vote itself has. A line
    outside the film cannot be a real match (step F0c: 0 of 524 correct
    matches failed it on dev).
    """
    return start_s >= -tolerance_s and start_s + speed * clip_s <= film_s + tolerance_s


def count_tight_inliers(matches: Matches, line: LineVote, tolerance_s: float) -> int:
    """Distinct voters of line's film with a match within tolerance_s of the line."""
    return _distinct_voters(matches.voter_id[near_line_mask(matches, line, tolerance_s)])
