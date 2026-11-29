"""Reference vote counting for tests only; the package never imports it.

A frozen copy of sceneit.voting's exact counting before the pruning of
2026-11-29: every bin pair at every grid speed is counted exactly. Kept on
purpose as a second copy (an oracle): the pruned _winner must return the
same tuple on every input.
"""
from __future__ import annotations

import numpy as np

from sceneit.voting import _KEY_LIMIT, SPEED_STEP_RATIO, Matches, grid_steps, offset_bins


def vote_at_speed(matches: Matches, speed: float) -> tuple[int, int, int]:
    """(votes, film index, first bin) of the best bin pair at one speed."""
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
    best = int(np.argmax(counts))
    film, bin_offset = divmod(int(keys[best]), width)
    return int(counts[best]), film, bin_offset + shift


def winner(matches: Matches) -> tuple[int, int, int, int]:
    """(votes, film index, grid step k, first bin): key (−votes, film, |k|, bin, k)."""
    candidates = []
    for k in grid_steps():
        votes, film, first_bin = vote_at_speed(matches, SPEED_STEP_RATIO**k)
        candidates.append(((-votes, film, abs(k), first_bin, k), (votes, film, k, first_bin)))
    return min(candidates)[1]
