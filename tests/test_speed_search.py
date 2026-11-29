"""sceneit.speed_search, voting.best_pair_at_slope, index.lookup_hash_rows,
and fingerprint.compute_hashes' anchor mask (speed step B1a)."""

import shutil

import numpy as np
import pytest

from sceneit import fingerprint, index, synthetic, voting
from sceneit import speed_search as ss
from sceneit.config import DEFAULT_SEED
from sceneit.ingest import cut_clip

import voting_oracle as oracle

_SKIP_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)

PEAKS = np.array([[10, 100], [20, 200], [40, 255]], dtype=np.int32)

# Grid step used by the tests (percent); the real one comes from B0's CSV.
TEST_STEP_PCT = 1.0

# Synthetic audio for real find_peaks output: 10 s, the unit-test fixture length.
FIXTURE_SECONDS = 10.0


def _real_peaks(film_index=0):
    samples = synthetic.synthesise_audio(film_index, FIXTURE_SECONDS, DEFAULT_SEED)
    return fingerprint.clip_peaks(np.asarray(samples, dtype=np.float32))


# ---------------------------------------------------------------------------
# Rescaling (moved from tests/test_measure_speed_rescale.py)
# ---------------------------------------------------------------------------


def test_stretch_rescales_frames_only():
    out = ss.rescale_peaks(PEAKS, 1.25, ss.STRETCH)
    assert out.tolist() == [[12, 100], [25, 200], [50, 255]]


def test_tape_also_divides_bins():
    out = ss.rescale_peaks(PEAKS, 1.25, ss.TAPE)
    assert out.tolist() == [[12, 80], [25, 160], [50, 204]]


def test_bins_leaving_the_range_are_dropped():
    out = ss.rescale_peaks(PEAKS, 0.8, ss.TAPE)   # bin 255 / 0.8 ≈ 319 ≥ MAX_FREQ_BIN
    assert out[:, 1].max() < fingerprint.MAX_FREQ_BIN
    assert len(out) == 2


@pytest.mark.parametrize("family", [ss.TAPE, ss.STRETCH])
def test_speed_one_is_identity(family):
    assert ss.rescale_peaks(PEAKS, 1.0, family).tolist() == PEAKS.tolist()


# ---------------------------------------------------------------------------
# Anchor subset
# ---------------------------------------------------------------------------


def test_anchor_frames_keep_every_nth_distinct_original_frame():
    peaks = np.array([[0, 5], [0, 9], [3, 7], [6, 1], [9, 2]], dtype=np.int32)
    assert ss.anchor_frames(peaks, 2).tolist() == [0, 6]
    assert ss.anchor_mask(peaks, 2).tolist() == [True, True, False, True, False]


def test_real_peaks_are_not_sorted_by_frame():
    """The fixture must exercise the argsort inside the hashing."""
    frames = _real_peaks()[:, 0]
    assert np.any(np.diff(frames) < 0)


def _filtered_by_anchor(peaks, mask, speed):
    """Full hashes at speed, kept when their anchor is a rescaled anchor peak."""
    rescaled, keep = ss._rescale(peaks, speed, ss.TAPE)
    anchor_frames = set(rescaled[mask[keep], 0].tolist())
    other_frames = set(rescaled[~mask[keep], 0].tolist())
    assert not anchor_frames & other_frames, "frame collision: pick another speed"
    return [h for h in fingerprint.compute_hashes(rescaled) if h[1] in anchor_frames]


@pytest.mark.parametrize("speed", [1.0, 1.25])
def test_masked_hashes_equal_full_hashes_filtered_by_anchor(speed):
    peaks = _real_peaks()
    mask = ss.anchor_mask(peaks, 8)
    assert 0 < mask.sum() < len(mask)
    got = ss.peak_hashes(peaks, speed, ss.TAPE, mask)
    assert got and got == _filtered_by_anchor(peaks, mask, speed)


def test_mask_follows_dropped_rows():
    # Row 2 (bin 255) is dropped at 0.8; the anchor on row 1 must stay on row 1.
    peaks = np.array([[10, 100], [20, 200], [40, 255], [45, 50]], dtype=np.int32)
    mask = np.array([False, True, False, False])
    hashes = ss.peak_hashes(peaks, 0.8, ss.TAPE, mask)
    assert {t for _, t in hashes} == {16}   # rint(20 × 0.8)


def test_no_mask_and_all_true_mask_equal_plain_hashes():
    peaks = _real_peaks()
    plain = fingerprint.compute_hashes(peaks)
    assert fingerprint.compute_hashes(peaks, anchor_mask=None) == plain
    assert fingerprint.compute_hashes(peaks, anchor_mask=np.ones(len(peaks), bool)) == plain


def test_search_uses_the_same_anchors_at_every_speed():
    peaks = _real_peaks()
    anchors = ss.anchor_frames(peaks, ss.ANCHOR_EVERY)
    for hashes in ss.search_hashes(peaks, TEST_STEP_PCT):
        wanted = set(np.rint(anchors * hashes.speed).astype(int).tolist())
        assert set(hashes.anchors.tolist()) <= wanted


# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------


def test_speed_grid_contains_one_and_stays_in_range():
    grid = ss.speed_grid(TEST_STEP_PCT)
    assert 1.0 in grid
    assert voting.SPEED_MIN <= min(grid) and max(grid) <= voting.SPEED_MAX
    assert grid == sorted(grid)
    assert len(grid) == len(ss.grid_steps(TEST_STEP_PCT))


# ---------------------------------------------------------------------------
# Fixed-slope voting
# ---------------------------------------------------------------------------


def _random_matches(rng, n_films=3, speed=1.2345):
    films, q, f, v = [], [], [], []
    for film in range(n_films):
        start = rng.uniform(0, 200)
        for voter in range(int(rng.integers(3, 30))):
            t = voter * 0.3
            films.append(f"film_{film}"), q.append(t), f.append(start + speed * t), v.append(voter)
    for _ in range(int(rng.integers(0, 300))):
        films.append(f"film_{int(rng.integers(0, n_films))}")
        q.append(rng.uniform(0, 30)), f.append(rng.uniform(0, 300)), v.append(int(rng.integers(0, 40)))
    return voting.build_matches(films, q, f, v)


def test_best_pair_at_slope_equals_oracle_at_one_speed(rng):
    speed = 1.2345   # off voting's grid on purpose
    for _ in range(200):
        matches = _random_matches(rng, n_films=int(rng.integers(1, 4)), speed=speed)
        assert voting.best_pair_at_slope(matches, speed, 0) == oracle.vote_at_speed(matches, speed)


def test_best_pair_at_slope_ties_go_to_the_lowest_film():
    # Two films with the same single line: film_a wins.
    matches = voting.build_matches(["b", "a", "b", "a"], [0, 0, 1, 1], [5, 5, 6.25, 6.25], [0, 0, 1, 1])
    assert voting.best_pair_at_slope(matches, 1.25) == oracle.vote_at_speed(matches, 1.25)
    assert voting.best_pair_at_slope(matches, 1.25)[1] == 0


def test_best_pair_at_slope_without_matches_is_none():
    assert voting.best_pair_at_slope(voting.build_matches([], [], [], []), 1.0) is None


# ---------------------------------------------------------------------------
# Lookup
# ---------------------------------------------------------------------------


@pytest.fixture
def tiny_db(tmp_path):
    conn = index.open_db(tmp_path / "tiny.db", create=True)
    rows = [(7, "b", 3), (7, "a", 9), (3, "a", 1), (9, "c", 4), (7, "a", 2), (3, "b", 5)]
    conn.executemany("INSERT INTO hashes(hash, film_id, t_anchor) VALUES (?,?,?)", rows)
    yield conn
    conn.close()


@pytest.mark.parametrize("batch_size", [1, 2, index.LOOKUP_BATCH])
def test_lookup_rows_are_sorted_and_independent_of_batch_size(tiny_db, batch_size):
    rows = index.lookup_hash_rows(tiny_db, [7, 3, 7, 42, 3], batch_size)
    got = list(zip(rows.hash.tolist(), rows.film_id.tolist(), rows.t_anchor.tolist()))
    assert got == [(3, "a", 1), (3, "b", 5), (7, "a", 2), (7, "a", 9), (7, "b", 3)]


def test_lookup_of_nothing_is_empty(tiny_db):
    assert len(index.lookup_hash_rows(tiny_db, [])) == 0
    assert len(index.lookup_hash_rows(tiny_db, [42])) == 0


# ---------------------------------------------------------------------------
# Join and scoring
# ---------------------------------------------------------------------------


def test_speed_matches_join_every_row_of_every_hash(tiny_db):
    rows = index.lookup_hash_rows(tiny_db, [3, 7, 42])
    hashes = ss.SpeedHashes(k=0, speed=1.25, values=np.array([7, 42, 3, 7]),
                            anchors=np.array([10, 11, 20, 30]))
    m = ss.speed_matches(hashes, rows)
    got = sorted(zip(np.array(m.film_ids)[m.film_index].tolist(), m.voter_id.tolist(),
                     m.film_time_s.tolist()))
    hop = index.HOP_S
    assert got == sorted([("a", 0, 2 * hop), ("a", 0, 9 * hop), ("b", 0, 3 * hop),
                          ("a", 2, 1 * hop), ("b", 2, 5 * hop),
                          ("a", 3, 2 * hop), ("a", 3, 9 * hop), ("b", 3, 3 * hop)])
    # At slope s the offset is film time − rescaled time.
    rescaled = hashes.anchors[m.voter_id] * hop
    assert np.allclose(m.film_time_s - hashes.speed * m.query_time_s, m.film_time_s - rescaled)


def _scored(score, film, k):
    return ss.SpeedCandidate(speed=1.01**k, k=k, hashes=10, score=score, film_id=film, start_s=0.0)


def test_candidates_sort_by_score_then_film_then_speed_nearest_one():
    cands = [_scored(5, "b", 0), _scored(9, "z", 7), _scored(5, "a", 3), _scored(5, "a", -3),
             _scored(5, "a", 1), _scored(0, None, 0)]
    order = [(c.score, c.film_id, c.k) for c in sorted(cands, key=ss.candidate_key)]
    assert order == [(9, "z", 7), (5, "a", 1), (5, "a", -3), (5, "a", 3), (5, "b", 0), (0, None, 0)]


def test_every_speed_is_scored_exactly(rng):
    """No best-so-far is shared across speeds: each score is the oracle's count."""
    peaks = _real_peaks()
    per_speed = ss.search_hashes(peaks, TEST_STEP_PCT, every=4)
    # Fake index: every hash value has rows in two films at random times.
    values = np.unique(np.concatenate([h.values for h in per_speed]))
    films = rng.choice(["a", "b"], size=2 * len(values))
    times = rng.integers(0, 2000, size=2 * len(values))
    order = np.lexsort((times, films, np.repeat(values, 2)))
    rows = index.HashRows(hash=np.repeat(values, 2)[order], film_id=films[order],
                          t_anchor=times[order])
    for hashes in per_speed:
        candidate = ss.score_speed(hashes, rows)
        matches = ss.speed_matches(hashes, rows)
        if len(matches) == 0:
            assert candidate.score == 0 and candidate.film_id is None
            continue
        votes, film, _ = oracle.vote_at_speed(matches, hashes.speed)
        assert candidate.score == votes
        assert candidate.film_id == matches.film_ids[film]
        assert candidate.hashes == len(hashes.values)


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_clean_clip_ranks_its_film_at_speed_one_first(tmp_path):
    conn = index.open_db(tmp_path / "audio.db", create=True)
    for film_index in (0, 1):
        film = tmp_path / f"film_{film_index}.mp4"
        synthetic.build_film(film_index, film, seconds=30.0, seed=DEFAULT_SEED)
        index.build_film_index(conn, f"film_{film_index}", film)
    clip = tmp_path / "clip.mp4"
    cut_clip(tmp_path / "film_1.mp4", clip, start_s=5.0, duration_s=FIXTURE_SECONDS)
    search = ss.search_speeds(conn, clip, TEST_STEP_PCT)
    best = search.candidates[0]
    assert best.film_id == "film_1"
    assert abs(best.k) <= 1
    assert [c.k for c in sorted(search.candidates, key=lambda c: c.k)] == ss.grid_steps(TEST_STEP_PCT)
    assert search.distinct_hashes <= search.hash_entries
