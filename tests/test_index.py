"""Audio step A: confidence (experiment 4c) and the batched lookup join.

The confidence tests fake the SQLite lookup and pass hashes directly, so
they need no ffmpeg and no real index. The lookup tests use a tmp SQLite DB.
"""

import numpy as np

from sceneit import index, voting
from sceneit.config import DEFAULT_SEED

QUERY_HASHES = 200
ON_LINE = 60             # query hashes with a match exactly on the line
LINE_START_S = 30.0
NOISE_PER_HASH = 3       # random matches per hash in another film
FILM_SECONDS = 600.0


QUERY = [(h, h) for h in range(QUERY_HASHES)]


def _fake_query(monkeypatch, matches):
    monkeypatch.setattr(index, "_lookup_matches", lambda conn, hashes, exclude_films=frozenset(): matches)


def _line_with_noise():
    rng = np.random.default_rng(DEFAULT_SEED)
    rows = [("a", h * index.HOP_S, LINE_START_S + h * index.HOP_S, h) for h in range(ON_LINE)]
    for h in range(QUERY_HASHES):
        for film_time in rng.uniform(0, FILM_SECONDS, NOISE_PER_HASH):
            rows.append(("b", h * index.HOP_S, float(film_time), h))
    return voting.build_matches(*zip(*rows))


def test_confidence_is_tight_inliers_over_query_hashes(monkeypatch):
    matches = _line_with_noise()
    _fake_query(monkeypatch, matches)
    result = index.query_hashes_result(None, QUERY)
    assert result.film_id == "a"
    assert result.tight_inliers == ON_LINE
    assert result.query_hashes == QUERY_HASHES
    assert result.confidence == ON_LINE / QUERY_HASHES
    assert result.pair_votes >= result.tight_inliers


def test_no_index_hits_gives_zero_confidence(monkeypatch):
    _fake_query(monkeypatch, voting.build_matches([], [], [], []))
    result = index.query_hashes_result(None, QUERY)
    assert result.film_id is None
    assert result.confidence == 0.0
    assert result.pair_votes == 0


def test_no_hashes_gives_none():
    assert index.query_hashes_result(None, []) is None


# ---------------------------------------------------------------------------
# Batched lookup + join against the per-hash lookup it replaced
# ---------------------------------------------------------------------------

INDEX_ROWS = [(7, "b", 3), (7, "a", 9), (3, "a", 1), (9, "c", 4), (7, "a", 2), (3, "b", 5)]
# Hash 7 occurs at three anchors and 3 at two; 42 is not in the index.
REPEATED_QUERY = [(7, 10), (3, 11), (7, 12), (42, 13), (7, 10), (3, 20), (9, 0)]


def _per_hash_reference(conn, query_hashes):
    """The lookup query_index used before B1b-prep: one SELECT per query hash."""
    out = set()
    for hash_no, (hash_val, t_query) in enumerate(query_hashes):
        for film_id, t_index in conn.execute(
                "SELECT film_id, t_anchor FROM hashes WHERE hash = ?", (hash_val,)):
            out.add((film_id, t_query * index.HOP_S, t_index * index.HOP_S, hash_no))
    return out


def _as_set(matches):
    films = np.array(matches.film_ids)[matches.film_index] if len(matches) else []
    return set(zip(list(films), matches.query_time_s.tolist(),
                   matches.film_time_s.tolist(), matches.voter_id.tolist()))


def test_batched_lookup_equals_per_hash_lookup_with_repeated_hashes(tmp_path):
    conn = index.open_db(tmp_path / "a.db", create=True)
    conn.executemany("INSERT INTO hashes(hash, film_id, t_anchor) VALUES (?,?,?)", INDEX_ROWS)
    matches = index._lookup_matches(conn, REPEATED_QUERY)
    expected = _per_hash_reference(conn, REPEATED_QUERY)
    assert _as_set(matches) == expected
    assert len(matches) == len(expected)          # no row lost or doubled
    # Voter 0 and voter 4 are the same (hash, anchor) but vote separately.
    assert (matches.voter_id == 0).sum() == (matches.voter_id == 4).sum() == 3
    conn.close()


def test_join_rows_divides_query_time_only():
    rows = index.HashRows(hash=np.array([5, 5]), film_id=np.array(["a", "b"]),
                          t_anchor=np.array([100, 200]))
    m = index.join_rows(np.array([5]), np.array([50]), rows, 1.25)
    assert m.query_time_s.tolist() == [50 * index.HOP_S / 1.25] * 2
    assert sorted(m.film_time_s.tolist()) == [100 * index.HOP_S, 200 * index.HOP_S]


def test_join_rows_without_hits_is_empty():
    rows = index.HashRows(hash=np.array([], dtype=np.int64), film_id=np.array([], dtype=str),
                          t_anchor=np.array([], dtype=np.int64))
    assert len(index.join_rows(np.array([1, 2]), np.array([0, 1]), rows, 1.0)) == 0


# --- exclude_films (step F0) ---------------------------------------------------


def test_without_films_drops_rows_and_keeps_order():
    rows = index.HashRows(hash=np.array([3, 3, 7, 7]), film_id=np.array(["a", "b", "a", "c"]),
                          t_anchor=np.array([1, 5, 2, 4]))
    kept = index.without_films(rows, frozenset({"a"}))
    assert kept.hash.tolist() == [3, 7] and kept.film_id.tolist() == ["b", "c"]
    assert kept.t_anchor.tolist() == [5, 4]
    assert index.without_films(rows, index.NO_EXCLUSION) is rows   # unchanged, not a copy


def test_lookup_with_exclusion_equals_lookup_without_that_film(tmp_path):
    conn = index.open_db(tmp_path / "a.db", create=True)
    conn.executemany("INSERT INTO hashes(hash, film_id, t_anchor) VALUES (?,?,?)", INDEX_ROWS)
    everything = _as_set(index._lookup_matches(conn, REPEATED_QUERY))
    assert _as_set(index._lookup_matches(conn, REPEATED_QUERY, index.NO_EXCLUSION)) == everything
    without_a = _as_set(index._lookup_matches(conn, REPEATED_QUERY, frozenset({"a"})))
    assert without_a == {m for m in everything if m[0] != "a"}
    conn.close()


def test_excluding_the_winner_gives_the_runner_up(monkeypatch):
    matches = _line_with_noise()
    monkeypatch.setattr(index, "lookup_hash_rows", lambda conn, values: _rows_from(matches))
    best = index.query_hashes_result(None, QUERY)
    runner_up = index.query_hashes_result(None, QUERY, exclude_films=frozenset({best.film_id}))
    assert best.film_id == "a" and runner_up.film_id == "b"
    assert runner_up.confidence < best.confidence
    alone = index.query_hashes_result(None, QUERY, exclude_films=frozenset({"a", "b"}))
    assert alone.film_id is None and alone.confidence == 0.0


def _rows_from(matches):
    """HashRows whose join with QUERY (hash h at anchor h) rebuilds matches."""
    films = np.array(matches.film_ids)[matches.film_index]
    order = np.lexsort((matches.film_time_s, films, matches.voter_id))
    return index.HashRows(
        hash=matches.voter_id[order],
        film_id=films[order],
        t_anchor=np.rint(matches.film_time_s[order] / index.HOP_S).astype(np.int64),
    )
