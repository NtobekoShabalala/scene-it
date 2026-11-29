"""sceneit.audio_query: pick, confirm, refine and the final A/B choice (step B1b)."""

import shutil

import numpy as np
import pytest

from sceneit import audio_query as aq
from sceneit import distort, index, synthetic
from sceneit.config import DEFAULT_SEED
from sceneit.film_durations import MissingDurationError
from sceneit.index import QueryResult
from sceneit.media import SAMPLE_RATE_HZ
from sceneit.ingest import cut_clip
from sceneit.speed_search import (RESAMPLE_STEP_PCT, TAPE_STEP_PCT, SpeedCandidate,
                                  resample_ratio)
from sceneit.voting import FIT_LINE, FIT_REJECTED

_SKIP_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)

RATIO = 1 + TAPE_STEP_PCT / 100


def _cand(k, film="a", score=10):
    return SpeedCandidate(speed=RATIO**k, k=k, hashes=100, score=score, film_id=film, start_s=1.0)


def _result(confidence, speed=1.0, film="a", fit=FIT_LINE, tight=None, hashes=1000):
    tight = int(confidence * hashes) if tight is None else tight
    return QueryResult(film_id=film, start_s=5.0, confidence=confidence, speed=speed, fit=fit,
                       tight_inliers=tight, query_hashes=hashes, pair_votes=tight)


def _confirmed(confidence, rank, slope=1.0, ratio=1.25, film="a", fit=FIT_LINE):
    return aq.Confirmed(search_rank=rank, ratio=ratio, slope=slope,
                        result=_result(confidence, speed=ratio * slope, film=film, fit=fit))


# ---------------------------------------------------------------------------
# Resample ratio
# ---------------------------------------------------------------------------


def test_resample_ratio():
    assert resample_ratio(1.25) == (5, 4)
    assert resample_ratio(1.0) == (1, 1)


# ---------------------------------------------------------------------------
# Picking
# ---------------------------------------------------------------------------


def test_pick_skips_same_film_within_two_steps_only():
    ranked = [_cand(53), _cand(54), _cand(51), _cand(53, film="b"), _cand(50), _cand(0)]
    picks = aq.pick_candidates(ranked, 3, 2)
    assert [(rank, c.film_id, c.k) for rank, c in picks] == [(1, "a", 53), (4, "b", 53), (5, "a", 50)]


def test_pick_skips_score_zero_and_may_return_fewer():
    ranked = [_cand(10), _cand(0, film=None, score=0), _cand(11)]
    assert [rank for rank, _ in aq.pick_candidates(ranked, 3, 2)] == [1]


def test_speed_one_pick_is_not_confirmed_but_uses_a_pick(monkeypatch):
    calls = []
    monkeypatch.setattr(aq, "confirm", lambda conn, samples, speed, rank, exclude_films=frozenset(): calls.append(rank) or
                        _confirmed(0.1, rank))
    picks = aq.pick_candidates([_cand(0), _cand(53), _cand(-30), _cand(20)], 3, 2)
    assert len(picks) == 3
    audio = type("Audio", (), {"samples": np.zeros(4, np.float32)})()
    confirmed = aq.confirm_candidates(None, audio, picks)
    assert calls == [2, 3]
    assert [c.search_rank for c in confirmed] == [2, 3]


# ---------------------------------------------------------------------------
# Confirm arithmetic
# ---------------------------------------------------------------------------


def test_confirm_speed_is_actual_ratio_times_slope(monkeypatch):
    monkeypatch.setattr(aq, "resample_hashes", lambda samples, speed: [(1, 1)])
    monkeypatch.setattr(aq, "query_hashes_result", lambda conn, hashes, exclude_films=frozenset(): _result(0.2, speed=1.004))
    speed = RATIO**53
    up, down = resample_ratio(speed)
    c = aq.confirm(None, np.zeros(4, np.float32), speed, search_rank=2)
    assert c.ratio == up / down and c.slope == 1.004
    assert c.result.speed == pytest.approx(up / down * 1.004)
    assert c.result.start_s == 5.0 and c.search_rank == 2


def test_confirm_without_a_film_is_none(monkeypatch):
    monkeypatch.setattr(aq, "resample_hashes", lambda samples, speed: [(1, 1)])
    monkeypatch.setattr(aq, "query_hashes_result",
                        lambda conn, hashes, exclude_films=frozenset(): QueryResult(film_id=None, start_s=0.0, confidence=0.0))
    assert aq.confirm(None, np.zeros(4, np.float32), 1.2, 1) is None


# ---------------------------------------------------------------------------
# Refine
# ---------------------------------------------------------------------------


def test_refine_runs_only_beyond_half_the_resample_step_on_a_fitted_line():
    half = RESAMPLE_STEP_PCT / 2 / 100
    assert not aq.needs_refine(_confirmed(0.1, 1, slope=1 + 0.9 * half))
    assert aq.needs_refine(_confirmed(0.1, 1, slope=1 - 1.1 * half))
    assert not aq.needs_refine(_confirmed(0.1, 1, slope=1.01, fit=FIT_REJECTED))


def test_refine_keeps_the_higher_confidence(monkeypatch):
    first = _confirmed(0.10, 2, slope=0.995, ratio=1.2444)
    better = _confirmed(0.30, 2, slope=1.0, ratio=1.2444 * 0.995)
    worse = _confirmed(0.05, 2)
    seen = []
    monkeypatch.setattr(aq, "confirm", lambda conn, s, speed, rank, exclude_films=frozenset(): seen.append(speed) or better)
    assert aq.refine(None, None, first) == (better, aq.REFINE_KEPT)
    assert seen == [pytest.approx(1.2444 * 0.995)]
    monkeypatch.setattr(aq, "confirm", lambda conn, s, speed, rank, exclude_films=frozenset(): worse)
    assert aq.refine(None, None, first) == (first, aq.REFINE_RAN)
    assert aq.refine(None, None, _confirmed(0.1, 1)) == (_confirmed(0.1, 1), aq.REFINE_NONE)


# ---------------------------------------------------------------------------
# Final choice
# ---------------------------------------------------------------------------


def test_a_wins_a_tie():
    a = _result(0.2)
    final = aq.choose(a, [_confirmed(0.2, 1, film="b")], None, None)
    assert final.film_id == "a" and final.confirm.route == aq.ROUTE_A
    assert final.confirm.search_rank is None
    assert final.confirm.b_film == "b" and final.confirm.b_confidence == 0.2


def test_b_wins_on_higher_confidence_and_records_both_passes():
    a = _result(0.01, tight=10, hashes=1000)
    final = aq.choose(a, [_confirmed(0.3, 3, film="b"), _confirmed(0.5, 4, film="c")], None, None)
    assert final.film_id == "c" and final.speed == pytest.approx(1.25)
    info = final.confirm
    assert (info.route, info.search_rank, info.refine) == (aq.ROUTE_B, 4, aq.REFINE_NONE)
    assert (info.a_tight_inliers, info.a_query_hashes) == (10, 1000)
    assert info.unrefined_confidence is None


def test_b_ties_go_to_the_better_search_rank():
    final = aq.choose(_result(0.0), [_confirmed(0.4, 3, film="b"), _confirmed(0.4, 2, film="c")],
                      None, None)
    assert final.film_id == "c" and final.confirm.search_rank == 2


def test_no_confirm_keeps_a():
    final = aq.choose(_result(0.2), [], None, None)
    assert final.confirm.route == aq.ROUTE_A and final.confirm.b_confidence is None


def test_refined_result_records_the_unrefined_one(monkeypatch):
    first = _confirmed(0.10, 1, slope=0.995)
    better = _confirmed(0.30, 1)
    monkeypatch.setattr(aq, "confirm", lambda conn, s, speed, rank, exclude_films=frozenset(): better)
    final = aq.choose(_result(0.05), [first], None, None)
    info = final.confirm
    assert info.route == aq.ROUTE_B and info.refine == aq.REFINE_KEPT
    assert info.unrefined_confidence == 0.10 and info.b_confidence == 0.30


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_tape_sped_clip_is_found_by_the_confirm_pass(tmp_path):
    conn = index.open_db(tmp_path / "audio.db", create=True)
    for film_index in (0, 1):
        film = tmp_path / f"film_{film_index}.mp4"
        synthetic.build_film(film_index, film, seconds=30.0, seed=DEFAULT_SEED)
        index.build_film_index(conn, f"film_{film_index}", film)
    clean = tmp_path / "clean.mp4"
    cut_clip(tmp_path / "film_1.mp4", clean, start_s=5.0, duration_s=10.0)
    sped = tmp_path / "sped.mp4"
    distort._apply_speed(clean, sped, False, True, distort._probe_audio_rate(clean))
    result = aq.query_index(conn, sped)
    assert result.film_id == "film_1"
    assert result.confirm.route == aq.ROUTE_B
    assert abs(result.speed / distort.SPEED_FACTOR - 1) <= RESAMPLE_STEP_PCT / 100
    assert abs(result.start_s - 5.0) <= 2.0


# --- exclude_films (step F0) ---------------------------------------------------


def test_exclusion_reaches_step_a_the_search_and_every_confirm(monkeypatch, films_conn):
    seen = {}
    excluded = frozenset({"a"})
    monkeypatch.setattr(aq, "query_decoded", lambda conn, audio, ex: seen.setdefault("a", ex)
                        and _result(0.1))
    monkeypatch.setattr(aq, "search_peaks", lambda conn, peaks, step, ex: seen.setdefault("search", ex)
                        and None)
    monkeypatch.setattr(aq, "confirm_candidates",
                        lambda conn, audio, picks, ex: seen.setdefault("confirm", ex) and [])
    audio = type("Audio", (), {"peaks": np.zeros((0, 2)), "samples": np.zeros(4, np.float32)})()
    aq.query_decoded_with_speed(films_conn({"a": 600.0}), audio, exclude_films=excluded,
                                accept_threshold=None)
    assert seen == {"a": excluded, "search": excluded, "confirm": excluded}


def test_refine_passes_the_exclusion_to_its_confirm(monkeypatch):
    half = RESAMPLE_STEP_PCT / 2 / 100
    first = _confirmed(0.1, 1, slope=1 + 3 * half)
    got = []
    monkeypatch.setattr(aq, "confirm", lambda conn, s, speed, rank, exclude_films=frozenset():
                        got.append(exclude_films) or None)
    aq.refine(None, None, first, frozenset({"b"}))
    assert got == [frozenset({"b"})]


def test_line_validity_is_set_from_start_speed_and_clip_length(films_conn):
    conn = films_conn({"short": 20.0})
    inside = _result(0.3, film="short")                         # start 5.0, speed 1.0
    assert aq.with_line_validity(conn, inside, clip_s=10.0).line_valid is True
    assert aq.with_line_validity(conn, inside, clip_s=16.0).line_valid is False
    none = QueryResult(film_id=None, start_s=0.0, confidence=0.0)
    assert aq.with_line_validity(conn, none, clip_s=10.0).line_valid is None


def test_line_validity_fails_loudly_without_a_stored_duration(films_conn):
    with pytest.raises(MissingDurationError):
        aq.with_line_validity(films_conn({}), _result(0.3, film="unknown"), clip_s=10.0)


# --- cascade (step F3c) ------------------------------------------------------------

CASCADE_THRESHOLD = 0.01
CLIP_SAMPLES = 10 * SAMPLE_RATE_HZ   # a 10 s clip


def _fake_audio():
    return type("Audio", (), {"peaks": np.zeros((0, 2)),
                              "samples": np.zeros(CLIP_SAMPLES, np.float32)})()


def _cascade_run(monkeypatch, conn, step_a, threshold=CASCADE_THRESHOLD):
    """Run the query with step A faked; returns (result, did step B run)."""
    ran = []
    monkeypatch.setattr(aq, "query_decoded", lambda conn, audio, ex: step_a)
    monkeypatch.setattr(aq, "search_peaks", lambda *a: ran.append("search") or None)
    result = aq.query_decoded_with_speed(conn, _fake_audio(), accept_threshold=threshold)
    return result, bool(ran)


def test_cascade_returns_an_accepted_step_a_without_step_b(monkeypatch, films_conn):
    result, step_b = _cascade_run(monkeypatch, films_conn({"a": 600.0}), _result(0.3))
    assert not step_b
    assert result.confirm.route == aq.ROUTE_CASCADE and result.confirm.refine == aq.REFINE_NONE
    assert result.confirm.b_film is None and result.confirm.a_confidence == 0.3
    assert result.line_valid is True and result.confidence == 0.3


def test_cascade_runs_step_b_below_the_threshold(monkeypatch, films_conn):
    result, step_b = _cascade_run(monkeypatch, films_conn({"a": 600.0}), _result(0.005))
    assert step_b and result.confirm.route == aq.ROUTE_A


def test_cascade_accepts_a_score_equal_to_the_threshold(monkeypatch, films_conn):
    _, step_b = _cascade_run(monkeypatch, films_conn({"a": 600.0}), _result(CASCADE_THRESHOLD))
    assert not step_b


def test_cascade_runs_step_b_on_an_invalid_line(monkeypatch, films_conn):
    # start 5.0 s + 10 s clip runs past a 12 s film: the line is invalid.
    result, step_b = _cascade_run(monkeypatch, films_conn({"a": 12.0}), _result(0.3))
    assert step_b and result.line_valid is False


def test_no_threshold_always_runs_step_b(monkeypatch, films_conn):
    _, step_b = _cascade_run(monkeypatch, films_conn({"a": 600.0}), _result(0.3), threshold=None)
    assert step_b


def test_cascade_default_is_the_fusion_audio_threshold():
    from sceneit import fusion
    assert aq.DEFAULT_ACCEPT_THRESHOLD == fusion.DEFAULT_THRESHOLDS.audio
