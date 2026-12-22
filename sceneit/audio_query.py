"""The audio query: step A, then the tape speed search and its confirm pass (B1b).

1. Step A: the clip's hashes as they are, offset/line vote (index.query_decoded).
   Cascade (step F3c, experiment 6c): if step A already clears the audio
   acceptance rule (fusion.PathAnswer.clears: a film, a valid line and
   confidence >= accept_threshold), it is returned as it is, with route
   ROUTE_CASCADE, and steps 2-6 are skipped. accept_threshold=None turns the
   cascade off (the full query, as in experiment 6b).
2. Search (B1a): rescaled anchor-subset peaks at every tape grid speed
   (speed_search.search_peaks). The search is fast but only ranks speeds.
3. Pick CONFIRM_COUNT candidates from the ranked list, skipping any with the
   same film within CANDIDATE_EXCLUSION_STEPS grid steps of one already
   picked. A pick at exactly 1.0 (k = 0) is not confirmed: resampling by 1/1
   reproduces step A's hashes, so it could only tie with A, and a tie goes
   to A. It still uses up one pick.
4. Confirm each pick at speed s: resample the audio by s (undoes asetrate),
   hash in full, batched lookup, voting.best_line with its guard and refits.
   After resampling the clip runs at about 1.0, so the fitted slope is near
   1; overall speed = (actual ratio up/down) × slope. The start is the
   line's intercept, which is film time at clip time 0 in both time bases.
   Confidence = tight inliers / that pass's query hashes.
5. Refine the best confirmed candidate once: if its line is fitted and
   |slope − 1| > RESAMPLE_STEP_PCT / 2, confirm again at ratio × slope, and
   keep whichever confirm has the higher confidence (a tie keeps the first).
6. The final result is the highest confidence among step A and the confirms.
   A tie goes to step A; among confirms, to the better search rank.

The clip is decoded once (fingerprint.decode_clip_audio) and shared by
every pass. See docs/notes.md (Speed confirm).

exclude_films (step F0): films treated as not indexed, in step A, the search
and every confirm. Left empty, the query is the normal one.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from sceneit import fusion
from sceneit.fingerprint import ClipAudio, decode_clip_audio
from sceneit.film_durations import film_seconds
from sceneit.media import SAMPLE_RATE_HZ
from sceneit.index import (NO_EXCLUSION, ConfirmInfo, QueryResult, query_decoded,
                           query_hashes_result)
from sceneit.speed_search import (RESAMPLE_STEP_PCT, TAPE_STEP_PCT, SpeedCandidate,
                                  resample_hashes, resample_ratio, search_peaks)
from sceneit.voting import FIT_LINE, line_inside_film

# Candidates confirmed per query. Set by the task; the budget rule (median
# audio query ≤ 2 s on dev) lowers it to 2 if 3 is over budget.
CONFIRM_COUNT = 3

# A candidate with the same film within this many tape grid steps of an
# already picked one is skipped: neighbouring speeds of one true speed.
# Set by the task.
CANDIDATE_EXCLUSION_STEPS = 2

# The refine runs when the confirm's fitted slope is further from 1.0 than
# half the resample method's grid step (B0): beyond that, B0's survival at
# the resampled speed is below the step rule's 0.80.
REFINE_SLOPE_TOLERANCE = RESAMPLE_STEP_PCT / 2 / 100

ROUTE_A = "A"
ROUTE_B = "B"
ROUTE_CASCADE = "cascade"  # step A cleared the audio threshold; step B skipped (F3c)

# The cascade's default threshold: the one fusion judges audio by, so a
# cascaded answer is one fusion would accept. Callers pass their own when the
# run uses another audio threshold (sceneit evaluate/query --threshold).
DEFAULT_ACCEPT_THRESHOLD = fusion.DEFAULT_THRESHOLDS.audio
REFINE_NONE = "none"
REFINE_RAN = "ran"    # refine ran, the first confirm was kept
REFINE_KEPT = "kept"  # refine ran and its confirm was kept


@dataclass(frozen=True)
class Confirmed:
    """One confirm pass: the search rank it came from and its result."""

    search_rank: int       # 1-based rank in the search list
    ratio: float           # actual resample factor up / down
    slope: float           # fitted slope in resampled time
    result: QueryResult    # speed already overall (ratio × slope)


def pick_candidates(candidates: list[SpeedCandidate], count: int,
                    exclusion_steps: int) -> list[tuple[int, SpeedCandidate]]:
    """(search rank, candidate) for up to count distinct candidates, best first.

    Walks the ranked list; skips score-0 entries and any entry with the same
    film within exclusion_steps grid steps of one already picked.
    """
    picked: list[tuple[int, SpeedCandidate]] = []
    for rank, candidate in enumerate(candidates, start=1):
        if len(picked) == count:
            break
        if candidate.score == 0:
            continue
        if any(p.film_id == candidate.film_id and abs(p.k - candidate.k) <= exclusion_steps
               for _, p in picked):
            continue
        picked.append((rank, candidate))
    return picked


def confirm(conn: sqlite3.Connection, samples: np.ndarray, speed: float,
            search_rank: int, exclude_films: frozenset[str] = NO_EXCLUSION) -> Confirmed | None:
    """Resample by speed, hash in full, vote as step A. None without a film."""
    up, down = resample_ratio(speed)
    ratio = up / down
    result = query_hashes_result(conn, resample_hashes(samples, speed),
                                 exclude_films=exclude_films)
    if result is None or result.film_id is None:
        return None
    search = None if result.search is None else replace(result.search, ratio=ratio)
    return Confirmed(search_rank=search_rank, ratio=ratio, slope=result.speed,
                     result=replace(result, speed=ratio * result.speed, search=search))


def _confirm_key(c: Confirmed) -> tuple[float, int]:
    """Higher confidence first, then the better search rank."""
    return (-c.result.confidence, c.search_rank)


def needs_refine(c: Confirmed) -> bool:
    return c.result.fit == FIT_LINE and abs(c.slope - 1.0) > REFINE_SLOPE_TOLERANCE


def refine(conn, samples, best: Confirmed,
           exclude_films: frozenset[str] = NO_EXCLUSION) -> tuple[Confirmed, str]:
    """(confirm to keep, REFINE_*): one more confirm at ratio × slope if needed."""
    if not needs_refine(best):
        return best, REFINE_NONE
    again = confirm(conn, samples, best.ratio * best.slope, best.search_rank, exclude_films)
    if again is not None and again.result.confidence > best.result.confidence:
        return again, REFINE_KEPT
    return best, REFINE_RAN


def confirm_candidates(conn, audio: ClipAudio, picks,
                       exclude_films: frozenset[str] = NO_EXCLUSION) -> list[Confirmed]:
    """Confirm every pick except one at exactly 1.0 (k = 0)."""
    confirmed = (confirm(conn, audio.samples, c.speed, rank, exclude_films)
                 for rank, c in picks if c.k != 0)
    return [c for c in confirmed if c is not None]


def _confirm_info(a: QueryResult, best: Confirmed | None, before: Confirmed | None,
                  route: str, refine_state: str) -> ConfirmInfo:
    info = ConfirmInfo(
        route=route,
        search_rank=best.search_rank if route == ROUTE_B else None,
        refine=refine_state,
        a_confidence=a.confidence, a_tight_inliers=a.tight_inliers, a_query_hashes=a.query_hashes,
    )
    if best is not None:
        b = best.result
        info = replace(info, b_film=b.film_id, b_start_s=b.start_s, b_speed=b.speed,
                       b_confidence=b.confidence, b_tight_inliers=b.tight_inliers,
                       b_query_hashes=b.query_hashes)
    if refine_state != REFINE_NONE:
        u = before.result
        info = replace(info, unrefined_start_s=u.start_s, unrefined_speed=u.speed,
                       unrefined_confidence=u.confidence)
    return info


def choose(a: QueryResult, confirmed: list[Confirmed], conn, samples,
           exclude_films: frozenset[str] = NO_EXCLUSION) -> QueryResult:
    """Step A or the best (refined) confirm; a tie goes to step A."""
    if not confirmed:
        return replace(a, confirm=_confirm_info(a, None, None, ROUTE_A, REFINE_NONE))
    first = min(confirmed, key=_confirm_key)
    best, refine_state = refine(conn, samples, first, exclude_films)
    route = ROUTE_B if best.result.confidence > a.confidence else ROUTE_A
    info = _confirm_info(a, best, first, route, refine_state)
    winner = best.result if route == ROUTE_B else a
    return replace(winner, confirm=info)


def step_a_accepted(a: QueryResult, threshold: float) -> bool:
    """Does step A (with line_valid set) clear the audio rule fusion applies?"""
    return fusion.PathAnswer(a.film_id, a.start_s, a.confidence, threshold,
                             a.line_valid).clears()


def query_decoded_with_speed(conn: sqlite3.Connection, audio: ClipAudio,
                             confirm_count: int = CONFIRM_COUNT,
                             exclude_films: frozenset[str] = NO_EXCLUSION,
                             accept_threshold: float | None = DEFAULT_ACCEPT_THRESHOLD,
                             on_speed_check: Callable[[], None] | None = None,
                             ) -> QueryResult | None:
    """Steps A, search, confirm, refine and the final choice on a decoded clip.

    With accept_threshold set, a step A that already clears it is returned
    without steps 2-6 (the cascade); None always runs them. on_speed_check is
    called once just before step 2, so only if the cascade did not stop it; it
    reports progress and cannot change the result.
    """
    a = query_decoded(conn, audio, exclude_films)
    if a is None:
        return None
    clip_s = len(audio.samples) / SAMPLE_RATE_HZ
    if accept_threshold is not None:
        checked = with_line_validity(conn, a, clip_s)
        if step_a_accepted(checked, accept_threshold):
            return replace(checked, confirm=_confirm_info(a, None, None, ROUTE_CASCADE,
                                                          REFINE_NONE))
    if on_speed_check is not None:
        on_speed_check()
    search = search_peaks(conn, audio.peaks, TAPE_STEP_PCT, exclude_films)
    picks = [] if search is None else pick_candidates(
        search.candidates, confirm_count, CANDIDATE_EXCLUSION_STEPS)
    confirmed = confirm_candidates(conn, audio, picks, exclude_films)
    return with_line_validity(conn, choose(a, confirmed, conn, audio.samples, exclude_films),
                              clip_s)


def with_line_validity(conn: sqlite3.Connection, result: QueryResult,
                       clip_s: float) -> QueryResult:
    """result with line_valid set (voting.line_inside_film); unchanged without a film.

    The film's duration comes from the index's films table (step F3a).
    """
    if result.film_id is None:
        return result
    film_s = film_seconds(conn, result.film_id)
    return replace(result, line_valid=line_inside_film(result.start_s, result.speed,
                                                       clip_s, film_s))


def query_index(conn: sqlite3.Connection, clip_path: Path | str,
                exclude_films: frozenset[str] = NO_EXCLUSION,
                accept_threshold: float | None = DEFAULT_ACCEPT_THRESHOLD,
                on_speed_check: Callable[[], None] | None = None) -> QueryResult | None:
    """The audio query on a clip file (decoded once). None when the clip has
    no audio or no hashes; otherwise always a result, whatever its confidence.
    accept_threshold, on_speed_check: see query_decoded_with_speed."""
    audio = decode_clip_audio(clip_path)
    if audio is None:
        return None
    return query_decoded_with_speed(conn, audio, exclude_films=exclude_films,
                                    accept_threshold=accept_threshold,
                                    on_speed_check=on_speed_check)
