"""Audio query confidence: tight inliers / query hashes (experiment 4c).

hashes_for_audio and the SQLite lookup are replaced with fakes, so these
tests need no ffmpeg and no real index.
"""

import numpy as np

from sceneit import index, voting
from sceneit.config import DEFAULT_SEED

QUERY_HASHES = 200
ON_LINE = 60             # query hashes with a match exactly on the line
LINE_START_S = 30.0
NOISE_PER_HASH = 3       # random matches per hash in another film
FILM_SECONDS = 600.0


def _fake_query(monkeypatch, matches):
    monkeypatch.setattr(
        index, "hashes_for_audio", lambda path: [(h, h) for h in range(QUERY_HASHES)]
    )
    monkeypatch.setattr(index, "_lookup_matches", lambda conn, hashes: matches)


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
    result = index.query_index(conn=None, clip_path="clip.mp4")
    assert result.film_id == "a"
    assert result.tight_inliers == ON_LINE
    assert result.query_hashes == QUERY_HASHES
    assert result.confidence == ON_LINE / QUERY_HASHES
    assert result.pair_votes >= result.tight_inliers


def test_no_index_hits_gives_zero_confidence(monkeypatch):
    _fake_query(monkeypatch, voting.build_matches([], [], [], []))
    result = index.query_index(conn=None, clip_path="clip.mp4")
    assert result.film_id is None
    assert result.confidence == 0.0
    assert result.pair_votes == 0
