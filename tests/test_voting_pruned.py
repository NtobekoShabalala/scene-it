"""Pruned vote counting returns exactly what full exact counting returns.

tests/voting_oracle.py counts every bin pair at every speed exactly; the
package skips pairs whose raw count cannot reach the best exact count.
"""
import numpy as np
import pytest

from sceneit import voting as vt
from sceneit.config import DEFAULT_SEED

import voting_oracle as oracle

RANDOM_SETS = 500
MAX_FILMS = 4
MAX_QUERY_S = 30.0
FILM_SECONDS = 300.0
LINE_POINTS = (2, 60)        # matches on the planted line, low..high
NOISE_POINTS = (0, 150)
MAX_VOTERS = 40              # few voters → many duplicate voters per pair
DUPLICATE_SHARE = 0.3        # line matches repeated with the same voter
JITTER_S = 0.15              # moves a duplicate within its bin or the next
TINY_CELL_CAP = 1            # forces the exact fallback at every speed


def _random_set(rng):
    """One match set; kind says which edge case was built in."""
    n_films = int(rng.integers(1, MAX_FILMS + 1))
    kind = rng.choice(["plain", "film_tie", "single_film"])
    if kind == "single_film":
        n_films = 1
    films, query_t, film_t, voters = [], [], [], []

    def add(film, q, f, v):
        films.append(f"film_{film}"), query_t.append(q), film_t.append(f), voters.append(v)

    k = int(rng.choice(vt.grid_steps()))
    speed = vt.SPEED_STEP_RATIO**k * (1 + rng.uniform(-0.002, 0.002))
    start = rng.uniform(0, FILM_SECONDS / 2)
    line = []
    for _ in range(int(rng.integers(*LINE_POINTS))):
        v = int(rng.integers(0, MAX_VOTERS))
        q = v * MAX_QUERY_S / MAX_VOTERS
        line.append((q, start + speed * q, v))
        if rng.random() < DUPLICATE_SHARE:
            line.append((q, start + speed * q + rng.uniform(-JITTER_S, JITTER_S), v))
    target = int(rng.integers(0, n_films))
    for q, f, v in line:
        add(target, q, f, v)
    if kind == "film_tie" and n_films > 1:
        other = (target + 1) % n_films
        for q, f, v in line:
            add(other, q, f, v)
    for _ in range(int(rng.integers(*NOISE_POINTS))):
        add(int(rng.integers(0, n_films)), rng.uniform(0, MAX_QUERY_S),
            rng.uniform(0, FILM_SECONDS), int(rng.integers(0, MAX_VOTERS)))
    return vt.build_matches(films, query_t, film_t, voters)


def _random_sets():
    rng = np.random.default_rng(DEFAULT_SEED)
    return [_random_set(rng) for _ in range(RANDOM_SETS)]


def _tied_pairs(matches):
    """Every (k, film, first bin) whose distinct-voter count equals the winner's."""
    votes = oracle.winner(matches)[0]
    tied = set()
    for k in vt.grid_steps():
        bins = vt.offset_bins(matches, vt.SPEED_STEP_RATIO**k)
        votes_cast = {(int(f), int(b), int(v))
                      for f, b0, v in zip(matches.film_index, bins, matches.voter_id)
                      for b in (b0, b0 - 1)}
        counts = {}
        for f, b, _ in votes_cast:
            counts[f, b] = counts.get((f, b), 0) + 1
        tied |= {(k, f, b) for (f, b), n in counts.items() if n == votes}
    return tied


def test_pruned_winner_equals_oracle_on_random_sets():
    sets = _random_sets()
    for i, matches in enumerate(sets):
        assert vt._winner(matches) == oracle.winner(matches), i
    # The generator really produced each kind of tie and duplicate voters.
    tied = [_tied_pairs(m) for m in sets[:100]]
    assert sum(len({f for _, f, _ in t}) > 1 for t in tied) > 5      # across films
    assert sum(len({k for k, _, _ in t}) > 1 for t in tied) > 5      # across speeds
    assert sum(len(t) > len({(k, f) for k, f, _ in t}) for t in tied) > 5  # across bins
    assert any(len(m.voter_id) > len(np.unique(m.voter_id)) for m in sets)
    assert any(len(m.film_ids) == 1 for m in sets)


def test_best_line_equals_oracle_line(monkeypatch):
    sets = _random_sets()[:100]
    pruned = [vt.best_line(m) for m in sets]
    monkeypatch.setattr(vt, "_winner", lambda matches, min_votes: oracle.winner(matches))
    assert pruned == [vt.best_line(m) for m in sets]


def test_exact_fallback_equals_oracle(monkeypatch):
    monkeypatch.setattr(vt, "MAX_COUNT_CELLS", TINY_CELL_CAP)
    for i, matches in enumerate(_random_sets()[:100]):
        assert vt._winner(matches) == oracle.winner(matches), i


def test_isolated_lowest_bin_wins_on_lowest_pair_start():
    # One film, all matches in a single bin at speed 1.0: pairs (b−1, b) and
    # (b, b+1) tie, and the lowest bin wins, so first_bin is b − 1.
    rows = [("f", q, 50.0 + q, v) for v, q in enumerate([0.0, 1.0, 2.0, 3.0])]
    matches = vt.build_matches(*zip(*rows))
    result = vt._winner(matches)
    assert result == oracle.winner(matches)
    votes, film, k, first_bin = result
    assert (votes, k, first_bin) == (4, 0, round(50.0 / vt.OFFSET_BIN_S) - 1)


def test_raw_pair_counts_sum_neighbours_within_a_film():
    # Film 0: cells 1, 1, 2; film 1: cell 3. width 5 leaves cell 4 empty.
    film_index = np.array([0, 0, 0, 1])
    cells = np.array([1, 1, 2, 3])
    pairs = vt._raw_pair_counts(film_index, cells, n_films=2, width=5)
    assert pairs.tolist() == [[2, 3, 1, 0, 0], [0, 0, 1, 1, 0]]


def test_cell_layout_puts_lowest_pair_start_at_cell_zero():
    shift, width = vt._cell_layout(np.array([7, 9, 12]))
    assert shift == 6
    assert (12 - shift) == width - 2   # highest bin, then one empty top cell


def test_speed_order_starts_at_one_and_covers_the_grid():
    order = vt._speed_order()
    assert order[:3] == [0, -1, 1]
    assert sorted(order) == vt.grid_steps()


@pytest.mark.parametrize("best_votes", [0, 3, 1000])
def test_best_at_speed_is_exact_when_the_bar_is_reachable(best_votes):
    matches = _random_sets()[0]
    exact = oracle.vote_at_speed(matches, 1.0)
    result = vt._best_at_speed(matches, 0, best_votes)
    if exact[0] >= best_votes:
        assert result == exact
    else:
        assert result is None or result[0] < best_votes


def test_a_minimum_changes_nothing_but_the_lines_below_it():
    for i, matches in enumerate(_random_sets()[:100]):
        votes = oracle.winner(matches)[0]
        assert vt._winner(matches, votes) == oracle.winner(matches), i
        assert vt._winner(matches, votes + 1) is None, i
