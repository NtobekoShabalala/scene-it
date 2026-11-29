"""Speed search (step B1a): find a tape-speed clip's speed before matching.

A tape speed-up by s (asetrate: pitch and tempo) moves a peak at
(frame, bin) to about (frame / s, bin × s), so step A's hashes no longer
match. The search undoes candidate speeds: at every speed s of a log-spaced
grid anchored at 1.0, the clip's peaks are rescaled (frame × s, bin / s) and
rehashed. Only a fixed subset of anchors is hashed (every ANCHOR_EVERY-th
distinct original peak frame, chosen before rescaling, so the same anchors
are used at every speed); every peak is still a target. Each distinct hash
over all speeds is looked up once. Hashes from speed s vote only at slope s
(film_time = start + s × clip_time), and a speed's score is the best bin
pair's distinct-voter count over all films, counted exactly at every speed
by sceneit.voting.best_pair_at_slope.

Measured in step B0 (scripts/measure_speed_rescale.py); see docs/notes.md
(Speed search). The grid step comes from B0's survival CSV and is passed in.
"""
from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from sceneit import fingerprint, voting
from sceneit.index import NO_EXCLUSION, HashRows, join_rows, lookup_hash_rows, without_films

# Speed families (B0). Tape undoes frame × s and bin / s; stretch frames only.
TAPE = "tape"
STRETCH = "stretch"

# Grid steps (percent) from step B0's fixed rule: the step r is twice the
# speed error at which the median relative survival (net true-start
# survival ÷ its value at the true speed) first drops below 0.80, on the
# worse side. Computed by scripts/measure_speed_rescale.py (steps, median)
# from reports/2026-11-29_0827_speed_rescale.csv (90 dev clips):
# tape + peak method 0.4212993 % → 150 speeds; tape + resample 0.1372272 %.
# scripts/measure_speed_search.py checks the first against the CSV.
TAPE_STEP_PCT = 0.42130
RESAMPLE_STEP_PCT = 0.13723

# resample_poly up/down: Fraction(s).limit_denominator(this). The ratio
# error is below 1e-6, far under RESAMPLE_STEP_PCT. Set in B0.
RESAMPLE_MAX_DENOMINATOR = 1000

# Every N-th distinct original peak frame is an anchor frame. Chosen in B0
# (reports/2026-11-29_0838_speed_rescale_anchor_subsets.csv): 2.55 distinct
# lookups per query hash at N = 64.
ANCHOR_EVERY = 64


# ---------------------------------------------------------------------------
# Clip peaks and rescaling
# ---------------------------------------------------------------------------


def _rescale(peaks: np.ndarray, speed: float, family: str) -> tuple[np.ndarray, np.ndarray]:
    """(rescaled peaks, keep mask over the input rows); see rescale_peaks."""
    assert family in (TAPE, STRETCH), family
    frames = np.rint(peaks[:, 0] * speed).astype(np.int64)
    bins = peaks[:, 1].astype(np.int64)
    if family == TAPE:
        bins = np.rint(bins / speed).astype(np.int64)
    keep = (bins >= 0) & (bins < fingerprint.MAX_FREQ_BIN) & (frames >= 0)
    return np.column_stack([frames[keep], bins[keep]]).astype(np.int32), keep


def rescale_peaks(peaks: np.ndarray, speed: float, family: str) -> np.ndarray:
    """Undo a speed-up: frame → round(frame × s); tape also bin → round(bin / s).

    Peaks whose bin leaves [0, MAX_FREQ_BIN) are dropped. Row order is kept.
    """
    return _rescale(peaks, speed, family)[0]


def anchor_frames(peaks: np.ndarray, every: int) -> np.ndarray:
    """Every N-th distinct original (unscaled) peak frame: the search anchors."""
    return np.unique(peaks[:, 0])[::every]


def anchor_mask(peaks: np.ndarray, every: int) -> np.ndarray:
    """Bool per row of peaks: the row's original frame is an anchor frame."""
    return np.isin(peaks[:, 0], anchor_frames(peaks, every))


def peak_hashes(peaks: np.ndarray, speed: float, family: str,
                anchors: np.ndarray | None = None) -> list[tuple[int, int]]:
    """(hash, anchor frame in rescaled frames) via fingerprint.compute_hashes.

    anchors: optional bool per row of the ORIGINAL peaks (anchor_mask); it
    follows each row through rescaling. None: every peak is an anchor.
    """
    rescaled, keep = _rescale(peaks, speed, family)
    mask = None if anchors is None else np.asarray(anchors, dtype=bool)[keep]
    return fingerprint.compute_hashes(rescaled, anchor_mask=mask)


def resample_ratio(speed: float) -> tuple[int, int]:
    """(up, down) for resample_poly: the clip becomes about `speed` times longer.

    The actual factor is up / down, not speed.
    """
    ratio = Fraction(speed).limit_denominator(RESAMPLE_MAX_DENOMINATOR)
    return ratio.numerator, ratio.denominator


def resample_hashes(samples: np.ndarray, speed: float) -> list[tuple[int, int]]:
    """Tape undo: resample the audio by s (undoes asetrate), then hash in full."""
    up, down = resample_ratio(speed)
    resampled = resample_poly(samples, up, down).astype(np.float32)
    return fingerprint._hashes_from_chunks([resampled])


# ---------------------------------------------------------------------------
# Speed grid
# ---------------------------------------------------------------------------


def grid_steps(step_pct: float) -> list[int]:
    """Every k with (1 + r)^k inside [voting.SPEED_MIN, voting.SPEED_MAX]."""
    log_ratio = math.log(1 + step_pct / 100)
    k_low = math.ceil(math.log(voting.SPEED_MIN) / log_ratio)
    k_high = math.floor(math.log(voting.SPEED_MAX) / log_ratio)
    return list(range(k_low, k_high + 1))


def speed_grid(step_pct: float) -> list[float]:
    """(1 + r)^k for every k of grid_steps, ascending; contains 1.0."""
    ratio = 1 + step_pct / 100
    return [ratio**k for k in grid_steps(step_pct)]


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpeedHashes:
    """The anchor subset's hashes at one grid speed."""

    k: int
    speed: float
    values: np.ndarray   # int64 hash values
    anchors: np.ndarray  # int64 anchor frames, in rescaled frames


@dataclass(frozen=True)
class SpeedCandidate:
    """One grid speed's best (film, start) at slope speed."""

    speed: float
    k: int
    hashes: int            # anchor-subset hashes at this speed
    score: int             # distinct voters in the best bin pair; 0: no match
    film_id: str | None    # None when score is 0
    start_s: float | None  # midpoint of the winning bin pair; None when score is 0


@dataclass
class SpeedSearch:
    candidates: list[SpeedCandidate]  # every grid speed once, best first
    distinct_hashes: int              # lookups made
    hash_entries: int                 # hashes over all speeds, before de-duplication
    stage_ms: dict[str, float] = field(default_factory=dict)


def search_hashes(peaks: np.ndarray, step_pct: float,
                  every: int = ANCHOR_EVERY) -> list[SpeedHashes]:
    """The anchor subset's tape-rescaled hashes at every grid speed."""
    anchors = anchor_mask(peaks, every)
    ratio = 1 + step_pct / 100
    out = []
    for k in grid_steps(step_pct):
        speed = ratio**k
        hashes = peak_hashes(peaks, speed, TAPE, anchors)
        values, frames = (np.asarray(hashes, dtype=np.int64).reshape(-1, 2).T)
        out.append(SpeedHashes(k=k, speed=speed, values=values, anchors=frames))
    return out


def speed_matches(hashes: SpeedHashes, rows: HashRows) -> voting.Matches:
    """One speed's hashes joined with the looked-up rows (index.join_rows).

    Voter = the hash's index at this speed. Query time is clip time
    (rescaled frame × HOP_S / s), so at slope s the offset is
    film time − rescaled time.
    """
    return join_rows(hashes.values, hashes.anchors, rows, hashes.speed)


def score_speed(hashes: SpeedHashes, rows: HashRows) -> SpeedCandidate:
    """Exact best pair at slope hashes.speed (best_votes = 0: no shared bar)."""
    matches = speed_matches(hashes, rows)
    best = voting.best_pair_at_slope(matches, hashes.speed, 0)
    if best is None:
        return SpeedCandidate(hashes.speed, hashes.k, len(hashes.values), 0, None, None)
    votes, film, first_bin = best
    return SpeedCandidate(hashes.speed, hashes.k, len(hashes.values), votes,
                          matches.film_ids[film], (first_bin + 0.5) * voting.OFFSET_BIN_S)


def candidate_key(candidate: SpeedCandidate) -> tuple:
    """Best first: most votes, lowest film_id, speed nearest 1.0 (|k|), lower speed."""
    return (-candidate.score, candidate.film_id or "", abs(candidate.k), candidate.k)


def _timed(fn, *args):
    started = time.perf_counter()
    value = fn(*args)
    return value, (time.perf_counter() - started) * 1000.0


def search_speeds(conn: sqlite3.Connection, clip_path: Path | str,
                  step_pct: float) -> SpeedSearch | None:
    """Decode the clip once, then search_peaks. None when it has no audio peaks."""
    started = time.perf_counter()
    audio = fingerprint.decode_clip_audio(clip_path)
    decode_ms = (time.perf_counter() - started) * 1000.0
    if audio is None:
        return None
    search = search_peaks(conn, audio.peaks, step_pct)
    if search is not None:
        search.stage_ms["decode"] = decode_ms
    return search


def search_peaks(conn: sqlite3.Connection, peaks: np.ndarray, step_pct: float,
                 exclude_films: frozenset[str] = NO_EXCLUSION) -> SpeedSearch | None:
    """Every grid speed's (score, film_id, start_s), best first.

    peaks are the clip's whole-clip peaks (fingerprint.ClipAudio.peaks).
    None when there are no peaks. stage_ms: decode (filled by search_speeds;
    it covers the peak extraction), hash, lookup, vote. Rows of
    exclude_films are dropped after the lookup (index.without_films).
    """
    if len(peaks) == 0:
        return None
    stage_ms: dict[str, float] = {}
    per_speed, stage_ms["hash"] = _timed(search_hashes, peaks, step_pct)
    joined = np.concatenate([h.values for h in per_speed])
    rows, stage_ms["lookup"] = _timed(lookup_hash_rows, conn, joined)
    rows = without_films(rows, exclude_films)
    started = time.perf_counter()
    candidates = sorted((score_speed(h, rows) for h in per_speed), key=candidate_key)
    stage_ms["vote"] = (time.perf_counter() - started) * 1000.0
    return SpeedSearch(candidates=candidates, distinct_hashes=len(np.unique(joined)),
                       hash_entries=len(joined), stage_ms=stage_ms)
