#!/usr/bin/env python3
"""Speed handling step B0: how fast audio hash matches fall off with speed error.

Run from the project root:

    .venv/bin/python scripts/measure_speed_rescale.py [--split dev] [--seed 1234]

Extra checks, run only on request (the default run is unchanged):

    .venv/bin/python scripts/measure_speed_rescale.py --anchor-subsets 32 64 [--survival-csv <csv>]
    .venv/bin/python scripts/measure_speed_rescale.py --info-checks [--queries-csv <csv>]

--anchor-subsets: distinct hashes over the tape peak grid (step from the
survival CSV's rule) when anchors are every N-th original peak frame.
--info-checks: survival with no undo (s = 1.0) against the true-speed undo,
and step A's audio speed error from a `sceneit evaluate` queries CSV.
Each writes reports/<stamp>_speed_rescale_<name>.csv. The CSVs default to
the newest matching file in reports/ and the source is printed.

Step B will undo a clip's speed change before lookup: for each candidate
speed s, rescale the clip's spectrogram peaks and rehash. Hashes match only
on exact values, so the grid step is limited by rounding. This script
measures, per sped-up dev clip and per speed error δ, the fraction of query
hashes that still match the true film at the true start, minus a chance
baseline 60 s away. A fixed rule turns the curves into a grid step. It also
counts the distinct hashes a whole speed grid would look up (without looking
them up).

Families: tape (speed125, asetrate: pitch and tempo) undoes frequency bin / s
and time × s; stretch (speed125p, atempo: tempo only) undoes time × s.
Methods: "peak" rescales the clip's peaks and rehashes; "resample" (tape
only) resamples the audio by s and hashes normally.

Hashing is the package's own (sceneit.fingerprint); nothing is reimplemented.
Not imported by the package. Reads the index; writes two CSVs to reports/.
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from sceneit import evaluate, fingerprint, index, ingest, media, voting
from sceneit.config import DEFAULT_SEED
from sceneit.distort import SPEED_FACTOR

REPORTS_DIR = Path("reports")

TAPE = "tape"
STRETCH = "stretch"
PEAK = "peak"
RESAMPLE = "resample"
# Search-pass rows (family "both"): peak method at each family's chosen step.
SEARCH_METHOD = "peak:tape{tape:.3f}%/stretch{stretch:.3f}%"

# Distortion type → family; the families step B has to undo.
FAMILY_OF = {"speed125": TAPE, "speed125p": STRETCH, "crop916c+speed125p": STRETCH}
METHODS_OF = {TAPE: (PEAK, RESAMPLE), STRETCH: (PEAK,)}

# Speed errors measured, in percent: s = SPEED_FACTOR × (1 + δ/100). Set by the task.
DELTAS_PCT = (0.0, 0.1, -0.1, 0.25, -0.25, 0.5, -0.5, 1.0, -1.0, 2.0, -2.0)

# A hash survives if its true-film match lies within this of the true start:
# half of one voting.OFFSET_BIN_S.
SURVIVAL_WINDOW_S = voting.OFFSET_BIN_S / 2

# Chance baseline: the same count at a start this far away, where only random hits land.
BASELINE_SHIFT_S = 60.0

# Step rule: relative survival at the worst point between grid speeds must stay >= this.
MIN_RELATIVE_SURVIVAL = 0.80

# Candidate grid steps (percent) whose lookup cost is counted. Set by the task.
STEP_CANDIDATES_PCT = (0.25, 0.5, 1.0, 2.0)

# Search pass: every N-th distinct original peak frame is an anchor frame.
SEARCH_ANCHOR_EVERY = (1, 2, 4, 8, 16)

# resample_poly up/down: Fraction(s).limit_denominator(this). Set by the task;
# the ratio error is below 1e-6, far under the smallest δ measured.
RESAMPLE_MAX_DENOMINATOR = 1000

# Lookup cost: ms per 1 000 query hashes, the least-squares slope in
# reports/2026-11-29_0020_audio_profile.csv (scaling, lookup vs query_hashes).
LOOKUP_MS_PER_1000_HASHES = 21.28
# The same slope after fix 1 (reports/2026-11-29_0451_audio_profile.csv),
# shown as a sensitivity line only.
LOOKUP_MS_PER_1000_HASHES_WARM = 12.83

# Quantiles of per-clip relative survival shown next to the median.
LOW_QUANTILE = 0.25
HIGH_QUANTILE = 0.75


# ---------------------------------------------------------------------------
# Hashing at a candidate speed
# ---------------------------------------------------------------------------


def clip_samples(path: Path) -> np.ndarray:
    """The whole clip's canonical audio as one float32 array (clips are ≤ 30 s)."""
    chunks = list(media.audio_chunks(path))
    if not chunks:
        return np.empty(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def clip_peaks(samples: np.ndarray) -> np.ndarray:
    """(n, 2) [frame, bin] peaks of the whole clip, with the package's functions."""
    return fingerprint.find_peaks(fingerprint.stft_magnitude(samples))


def rescale_peaks(peaks: np.ndarray, speed: float, family: str) -> np.ndarray:
    """Undo a speed-up: frame → round(frame × s); tape also bin → round(bin / s).

    Peaks whose bin leaves [0, MAX_FREQ_BIN) are dropped. Row order is kept.
    """
    assert family in (TAPE, STRETCH), family
    frames = np.rint(peaks[:, 0] * speed).astype(np.int64)
    bins = peaks[:, 1].astype(np.int64)
    if family == TAPE:
        bins = np.rint(bins / speed).astype(np.int64)
    keep = (bins >= 0) & (bins < fingerprint.MAX_FREQ_BIN) & (frames >= 0)
    return np.column_stack([frames[keep], bins[keep]]).astype(np.int32)


def peak_hashes(peaks: np.ndarray, speed: float, family: str) -> list[tuple[int, int]]:
    """(hash, anchor frame in rescaled frames) via fingerprint.compute_hashes."""
    return fingerprint.compute_hashes(rescale_peaks(peaks, speed, family))


def resample_ratio(speed: float) -> tuple[int, int]:
    """(up, down) for resample_poly: the clip becomes `speed` times longer."""
    ratio = Fraction(speed).limit_denominator(RESAMPLE_MAX_DENOMINATOR)
    return ratio.numerator, ratio.denominator


def resample_hashes(samples: np.ndarray, speed: float) -> list[tuple[int, int]]:
    """Tape only: resample the audio by s (undoes asetrate), then hash normally."""
    up, down = resample_ratio(speed)
    resampled = resample_poly(samples, up, down).astype(np.float32)
    return fingerprint._hashes_from_chunks([resampled])


def check_identity(path: Path, peaks: np.ndarray) -> None:
    """At s = 1.0 the peak method must reproduce hashes_for_audio exactly."""
    expected = fingerprint.hashes_for_audio(path)
    for family in (TAPE, STRETCH):
        got = peak_hashes(peaks, 1.0, family)
        assert got == expected, f"s=1.0 identity failed: {path} ({family})"


# ---------------------------------------------------------------------------
# Survival
# ---------------------------------------------------------------------------


def survival_count(matches: voting.Matches, clip_time_s: np.ndarray, film_id: str,
                   true_speed: float, start_s: float) -> int:
    """Distinct query hashes with a match on film_id whose
    film_time − true_speed × clip_time lies within SURVIVAL_WINDOW_S of start_s."""
    if film_id not in matches.film_ids:
        return 0
    film = matches.film_ids.index(film_id)
    offsets = matches.film_time_s - true_speed * clip_time_s
    close = (matches.film_index == film) & (np.abs(offsets - start_s) <= SURVIVAL_WINDOW_S)
    return len(np.unique(matches.voter_id[close]))


def baseline_start(true_start_s: float, true_speed: float, clip_s: float, film_s: float) -> float:
    """true start + BASELINE_SHIFT_S, or − BASELINE_SHIFT_S if that runs past the film's end."""
    if true_start_s + BASELINE_SHIFT_S + true_speed * clip_s <= film_s:
        return true_start_s + BASELINE_SHIFT_S
    return true_start_s - BASELINE_SHIFT_S


@dataclass
class SurvivalRow:
    path: str
    distortion_type: str
    family: str
    method: str
    delta_pct: float
    speed: float
    query_hashes: int
    true_count: int
    baseline_count: int
    hash_ms: float

    @property
    def survival(self) -> float:
        return self.true_count / self.query_hashes if self.query_hashes else 0.0

    @property
    def baseline(self) -> float:
        return self.baseline_count / self.query_hashes if self.query_hashes else 0.0

    @property
    def net(self) -> float:
        return self.survival - self.baseline


def measure_speed(conn, hashes, speed, row, family, method, delta_pct,
                  start_baseline, hash_ms) -> SurvivalRow:
    """Look the hashes up once and count true-start and baseline survivors."""
    matches = index._lookup_matches(conn, hashes)
    clip_time_s = matches.query_time_s / speed  # rescaled anchor frames → clip seconds
    return SurvivalRow(
        path=row.path.as_posix(), distortion_type=row.distortion_type, family=family,
        method=method, delta_pct=delta_pct, speed=speed, query_hashes=len(hashes),
        true_count=survival_count(matches, clip_time_s, row.film_id, SPEED_FACTOR,
                                  row.true_start_s),
        baseline_count=survival_count(matches, clip_time_s, row.film_id, SPEED_FACTOR,
                                      start_baseline),
        hash_ms=hash_ms,
    )


def _timed(fn, *args):
    started = time.perf_counter()
    value = fn(*args)
    return value, (time.perf_counter() - started) * 1000.0


def survival_rows_for_clip(conn, row, samples, peaks, film_s) -> list[SurvivalRow]:
    family = FAMILY_OF[row.distortion_type]
    clip_s = len(samples) / media.SAMPLE_RATE_HZ
    start_baseline = baseline_start(row.true_start_s, SPEED_FACTOR, clip_s, film_s)
    rows = []
    for method in METHODS_OF[family]:
        for delta_pct in DELTAS_PCT:
            speed = SPEED_FACTOR * (1 + delta_pct / 100)
            if method == PEAK:
                hashes, ms = _timed(peak_hashes, peaks, speed, family)
            else:
                hashes, ms = _timed(resample_hashes, samples, speed)
            rows.append(measure_speed(conn, hashes, speed, row, family, method, delta_pct,
                                      start_baseline, ms))
    return rows


# ---------------------------------------------------------------------------
# Step rule
# ---------------------------------------------------------------------------


def relative_by_clip(rows: list[SurvivalRow]) -> tuple[dict[float, list[float]], int]:
    """({δ: [net(δ)/net(0) per clip]}, clips excluded because net(0) <= 0).

    rows are one family and method, every δ for each clip.
    """
    by_clip: dict[str, dict[float, float]] = {}
    for r in rows:
        by_clip.setdefault(r.path, {})[r.delta_pct] = r.net
    relative: dict[float, list[float]] = {d: [] for d in DELTAS_PCT}
    excluded = 0
    for nets in by_clip.values():
        if nets[0.0] <= 0:
            excluded += 1
            continue
        for d in DELTAS_PCT:
            relative[d].append(nets[d] / nets[0.0])
    return relative, excluded


def worst_side_curve(curve: dict[float, float]) -> tuple[list[float], list[float]]:
    """(|δ| ascending, min of curve at +δ and −δ)."""
    magnitudes = sorted({abs(d) for d in curve})
    return magnitudes, [min(curve[m], curve[-m] if -m in curve else curve[m]) for m in magnitudes]


@dataclass(frozen=True)
class StepResult:
    step_pct: float   # r = 2 δ*
    capped: bool      # never dropped below the bar within the measured δ: r is a lower bound
    recovers: bool    # rose back above the bar after the first crossing (not used)


def step_from_curve(magnitudes: list[float], worst: list[float],
                    bar: float = MIN_RELATIVE_SURVIVAL) -> StepResult:
    """r = 2 δ*, δ* = the first |δ| where the curve drops below bar (linear
    interpolation between measured points)."""
    assert magnitudes[0] == 0.0 and magnitudes == sorted(magnitudes)
    for i in range(1, len(magnitudes)):
        if worst[i] < bar:
            d0, d1, v0, v1 = magnitudes[i - 1], magnitudes[i], worst[i - 1], worst[i]
            delta_star = d0 + (v0 - bar) / (v0 - v1) * (d1 - d0)
            recovers = any(v >= bar for v in worst[i + 1:])
            return StepResult(2 * delta_star, capped=False, recovers=recovers)
    return StepResult(2 * magnitudes[-1], capped=True, recovers=False)


def speed_grid(step_pct: float) -> list[float]:
    """(1 + r)^k for every k with values in [SPEED_MIN, SPEED_MAX]; contains 1.0."""
    ratio = 1 + step_pct / 100
    k_low = math.ceil(math.log(voting.SPEED_MIN) / math.log(ratio))
    k_high = math.floor(math.log(voting.SPEED_MAX) / math.log(ratio))
    return [ratio**k for k in range(k_low, k_high + 1)]


def around(grid: list[float], speed: float) -> tuple[float, float]:
    """(highest grid speed <= speed, lowest grid speed > speed)."""
    below = max(g for g in grid if g <= speed)
    above = min(g for g in grid if g > speed)
    return below, above


# ---------------------------------------------------------------------------
# Grid cost (no lookups)
# ---------------------------------------------------------------------------


def anchor_frames(peaks: np.ndarray, every: int) -> np.ndarray:
    """Every N-th distinct original (unscaled) peak frame: the search anchors."""
    return np.unique(peaks[:, 0])[::every]


def subset_hashes(hashes: list[tuple[int, int]], frames: np.ndarray, speed: float) -> np.ndarray:
    """Hash values whose rescaled anchor frame is one of the anchor frames × s.

    Below s = 1 two original frames can round to one rescaled frame, so a
    non-anchor may slip in: a slight overcount (conservative for the budget).
    """
    if not hashes:
        return np.empty(0, dtype=np.int64)
    values, anchors = np.asarray(hashes, dtype=np.int64).T
    wanted = np.rint(frames * speed).astype(np.int64)
    return values[np.isin(anchors, wanted)]


@dataclass
class GridCost:
    """Hash entries and distinct values over a whole grid, per anchor subset."""
    grid_speeds: int = 0
    entries: dict[int, int] = field(default_factory=dict)
    distinct: dict[int, np.ndarray] = field(default_factory=dict)


def peak_grid_cost(peaks: np.ndarray, family: str, step_pct: float,
                   every: tuple[int, ...] = SEARCH_ANCHOR_EVERY) -> GridCost:
    grid = speed_grid(step_pct)
    frames = {n: anchor_frames(peaks, n) for n in every}
    parts: dict[int, list[np.ndarray]] = {n: [] for n in every}
    for speed in grid:
        hashes = peak_hashes(peaks, speed, family)
        for n in every:
            parts[n].append(subset_hashes(hashes, frames[n], speed))
    cost = GridCost(grid_speeds=len(grid))
    for n in every:
        joined = np.concatenate(parts[n]) if parts[n] else np.empty(0, dtype=np.int64)
        cost.entries[n] = len(joined)
        cost.distinct[n] = np.unique(joined)
    return cost


def resample_grid_cost(samples: np.ndarray, step_pct: float) -> GridCost:
    """All anchors only: resampled peaks have no fixed original anchors."""
    grid = speed_grid(step_pct)
    parts = [np.asarray([h for h, _ in resample_hashes(samples, s)], dtype=np.int64)
             for s in grid]
    joined = np.concatenate(parts)
    return GridCost(grid_speeds=len(grid), entries={1: len(joined)},
                    distinct={1: np.unique(joined)})


@dataclass
class GridRow:
    path: str
    family: str      # TAPE, STRETCH or "both" (search pass: union of both grids)
    method: str
    step_pct: float
    anchor_every: int
    grid_speeds: int
    query_hashes: int    # hashes of the clip at s = 1.0, all anchors
    hash_entries: int
    distinct_hashes: int

    @property
    def est_lookup_ms(self) -> float:
        return self.distinct_hashes * LOOKUP_MS_PER_1000_HASHES / 1000


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def _q(values: list[float], fraction: float) -> float:
    return float(np.percentile(values, fraction * 100))


def survival_lines(rows: list[SurvivalRow]) -> list[str]:
    groups = sorted({(r.family, r.method) for r in rows})
    lines = [f"survival[{len(groups) * len(DELTAS_PCT)}]{{family,method,delta_pct,n,"
             "raw_med,baseline_med,rel_p25,rel_med,rel_p75,excluded}:"]
    for family, method in groups:
        group = [r for r in rows if (r.family, r.method) == (family, method)]
        relative, excluded = relative_by_clip(group)
        for d in sorted(DELTAS_PCT):
            at = [r for r in group if r.delta_pct == d]
            rel = relative[d]
            lines.append(
                f"  {family},{method},{d:+.2f},{len(at)},"
                f"{_q([r.survival for r in at], 0.5):.4f},{_q([r.baseline for r in at], 0.5):.4f},"
                f"{_q(rel, LOW_QUANTILE):.3f},{_q(rel, 0.5):.3f},{_q(rel, HIGH_QUANTILE):.3f},"
                f"{excluded}"
            )
    return lines


def steps(rows: list[SurvivalRow], fraction: float) -> dict[tuple[str, str], StepResult]:
    """Step rule per (family, method) on the given quantile curve."""
    result = {}
    for key in sorted({(r.family, r.method) for r in rows}):
        relative, _ = relative_by_clip([r for r in rows if (r.family, r.method) == key])
        curve = {d: _q(v, fraction) for d, v in relative.items()}
        result[key] = step_from_curve(*worst_side_curve(curve))
    return result


def step_lines(chosen, informational) -> list[str]:
    lines = [f"step[{len(chosen)}]{{family,method,r_pct,grid_speeds,around_1.25,"
             "capped,recovers,r_pct_p25_info}:"]
    for key, step in chosen.items():
        grid = speed_grid(step.step_pct)
        below, above = around(grid, SPEED_FACTOR)
        info = informational[key]
        lines.append(
            f"  {key[0]},{key[1]},{step.step_pct:.3f},{len(grid)},{below:.4f}/{above:.4f},"
            f"{str(step.capped).lower()},{str(step.recovers).lower()},"
            f"{info.step_pct:.3f}{'+' if info.capped else ''}"
        )
    return lines


def compare_tape_lines(rows: list[SurvivalRow], tape_step: StepResult | None) -> list[str]:
    tape = [r for r in rows if r.family == TAPE]
    if not tape or tape_step is None:
        return ["compare_tape: none"]
    worst = tape_step.step_pct / 2
    lines = ["compare_tape[2]{method,n,rel_med_at_worst,net_med_d0,raw_med_d0,hash_ms_med}:"]
    for method in (PEAK, RESAMPLE):
        group = [r for r in tape if r.method == method]
        relative, _ = relative_by_clip(group)
        curve = {d: _q(v, 0.5) for d, v in relative.items()}
        mags, low = worst_side_curve(curve)
        at_worst = float(np.interp(worst, mags, low))
        d0 = [r for r in group if r.delta_pct == 0.0]
        lines.append(
            f"  {method},{len(d0)},{at_worst:.3f},{_q([r.net for r in d0], 0.5):.4f},"
            f"{_q([r.survival for r in d0], 0.5):.4f},{_q([r.hash_ms for r in group], 0.5):.1f}"
        )
    return lines


def grid_lines(grid_rows: list[GridRow]) -> list[str]:
    keys = sorted({(g.family, g.method, g.step_pct, g.anchor_every) for g in grid_rows})
    lines = [f"grid_cost[{len(keys)}]{{family,method,step_pct,anchor_every,n,grid_speeds,"
             "distinct_per_query_hash_med,distinct_med,distinct_p90,est_lookup_ms_med,"
             "est_lookup_ms_p90,est_lookup_ms_med_warm}:"]
    for family, method, step_pct, every in keys:
        g = [r for r in grid_rows
             if (r.family, r.method, r.step_pct, r.anchor_every) == (family, method, step_pct, every)]
        distinct = [r.distinct_hashes for r in g]
        ratio = [r.distinct_hashes / r.query_hashes for r in g if r.query_hashes]
        lines.append(
            f"  {family},{method},{step_pct:.3f},{every},{len(g)},{g[0].grid_speeds},"
            f"{_q(ratio, 0.5):.2f},{_q(distinct, 0.5):.0f},{_q(distinct, 0.9):.0f},"
            f"{_q([r.est_lookup_ms for r in g], 0.5):.0f},{_q([r.est_lookup_ms for r in g], 0.9):.0f},"
            f"{_q(distinct, 0.5) * LOOKUP_MS_PER_1000_HASHES_WARM / 1000:.0f}"
        )
    return lines


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def eligible_rows(manifest: Path, split: str) -> list[evaluate.ManifestRow]:
    rows = [r for r in evaluate.load_manifest(manifest, split)
            if r.in_catalogue and r.distortion_type in FAMILY_OF]
    return [r for r in rows if media.has_audio(r.path)]


def write_csv(path: Path, header: list[str], records: list[list]) -> None:
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(records)


def survival_records(rows: list[SurvivalRow]) -> list[list]:
    return [[r.path, r.distortion_type, r.family, r.method, f"{r.delta_pct:.2f}", f"{r.speed:.6f}",
             r.query_hashes, r.true_count, f"{r.survival:.5f}", r.baseline_count,
             f"{r.baseline:.5f}", f"{r.net:.5f}", f"{r.hash_ms:.1f}"] for r in rows]


def grid_records(rows: list[GridRow]) -> list[list]:
    return [[g.path, g.family, g.method, f"{g.step_pct:.3f}", g.anchor_every, g.grid_speeds,
             g.query_hashes, g.hash_entries, g.distinct_hashes, f"{g.est_lookup_ms:.1f}"]
            for g in rows]


def grid_rows_for_clip(row, samples, peaks, family_steps) -> list[GridRow]:
    """Grid cost per family (peak; resample on tape clips) and the union of
    both families' grids at their chosen steps (the search pass)."""
    path = row.path.as_posix()
    query_hashes = len(fingerprint.compute_hashes(peaks))
    out: list[GridRow] = []
    chosen: dict[str, GridCost] = {}
    for family in (TAPE, STRETCH):
        chosen_step = family_steps[(family, PEAK)]
        for step_pct in sorted(set(STEP_CANDIDATES_PCT) | {chosen_step}):
            cost = peak_grid_cost(peaks, family, step_pct)
            if step_pct == chosen_step:
                chosen[family] = cost
            for n in SEARCH_ANCHOR_EVERY:
                out.append(GridRow(path, family, PEAK, step_pct, n, cost.grid_speeds,
                                   query_hashes, cost.entries[n], len(cost.distinct[n])))
    for n in SEARCH_ANCHOR_EVERY:
        union = np.union1d(chosen[TAPE].distinct[n], chosen[STRETCH].distinct[n])
        out.append(GridRow(path, "both", SEARCH_METHOD.format(tape=family_steps[(TAPE, PEAK)],
                                                              stretch=family_steps[(STRETCH, PEAK)]),
                           family_steps[(TAPE, PEAK)], n,
                           chosen[TAPE].grid_speeds + chosen[STRETCH].grid_speeds, query_hashes,
                           chosen[TAPE].entries[n] + chosen[STRETCH].entries[n], len(union)))
    if FAMILY_OF[row.distortion_type] == TAPE:
        resample_step = family_steps[(TAPE, RESAMPLE)]
        for step_pct in sorted(set(STEP_CANDIDATES_PCT) | {resample_step}):
            cost = resample_grid_cost(samples, step_pct)
            out.append(GridRow(path, TAPE, RESAMPLE, step_pct, 1, cost.grid_speeds,
                               query_hashes, cost.entries[1], len(cost.distinct[1])))
    return out


def run_measurement(args, conn, rows) -> None:
    """The default run: survival per δ, the step rule, grid cost."""
    film_s = film_durations(rows)
    clips = {}
    survival: list[SurvivalRow] = []
    for number, row in enumerate(rows, start=1):
        print(f"[survival {number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        samples = clip_samples(row.path)
        peaks = clip_peaks(samples)
        check_identity(row.path, peaks)
        clips[row.path] = (samples, peaks)
        survival += survival_rows_for_clip(conn, row, samples, peaks, film_s[row.film_id])

    chosen = steps(survival, 0.5)
    informational = steps(survival, LOW_QUANTILE)
    family_steps = {key: step.step_pct for key, step in chosen.items()}

    grid: list[GridRow] = []
    for number, row in enumerate(rows, start=1):
        print(f"[grid {number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        grid += grid_rows_for_clip(row, *clips[row.path], family_steps)

    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    survival_csv = REPORTS_DIR / f"{stamp}_speed_rescale.csv"
    grid_csv = REPORTS_DIR / f"{stamp}_speed_rescale_grid.csv"
    write_csv(survival_csv, list(SURVIVAL_CSV_COLUMNS), survival_records(survival))
    write_csv(grid_csv, ["path", "family", "method", "step_pct", "anchor_every", "grid_speeds",
                         "query_hashes", "hash_entries", "distinct_hashes", "est_lookup_ms"],
              grid_records(grid))

    lines = [f"speed_rescale: split={args.split} seed={args.seed} clips={len(rows)}",
             f"identity: {len(rows)}/{len(rows)}"]
    lines += survival_lines(survival)
    lines += step_lines(chosen, informational)
    lines += compare_tape_lines(survival, chosen.get((TAPE, PEAK)))
    lines += grid_lines(grid)
    lines += [f"survival_csv: {survival_csv.as_posix()}", f"grid_csv: {grid_csv.as_posix()}",
              "help[1]:", "  Run `.venv/bin/python scripts/measure_speed_rescale.py --split dev`"]
    print("\n".join(lines))


def film_durations(rows) -> dict[str, float]:
    return {f: ingest.film_duration(ingest.raw_film_path(f)) for f in sorted({r.film_id for r in rows})}


# ---------------------------------------------------------------------------
# On-request checks
# ---------------------------------------------------------------------------

SURVIVAL_CSV_COLUMNS = ("path", "distortion_type", "family", "method", "delta_pct", "speed",
                        "query_hashes", "true_count", "survival", "baseline_count",
                        "baseline", "net", "hash_ms")


def newest_report(pattern: str) -> Path | None:
    """The newest reports/ file matching pattern (stamps sort by time)."""
    found = sorted(REPORTS_DIR.glob(pattern))
    return found[-1] if found else None


def read_survival_csv(path: Path) -> list[SurvivalRow]:
    """SurvivalRows back from a survival CSV (derived columns recomputed)."""
    with path.open(newline="") as fh:
        return [SurvivalRow(path=r["path"], distortion_type=r["distortion_type"],
                            family=r["family"], method=r["method"],
                            delta_pct=float(r["delta_pct"]), speed=float(r["speed"]),
                            query_hashes=int(r["query_hashes"]), true_count=int(r["true_count"]),
                            baseline_count=int(r["baseline_count"]), hash_ms=float(r["hash_ms"]))
                for r in csv.DictReader(fh)]


def subset_ratios(peaks: np.ndarray, step_pct: float, every: tuple[int, ...]) -> tuple[int, dict[int, int]]:
    """(query hashes at s = 1.0, {N: distinct hashes over the tape peak grid})."""
    cost = peak_grid_cost(peaks, TAPE, step_pct, every)
    return len(peak_hashes(peaks, 1.0, TAPE)), {n: len(cost.distinct[n]) for n in every}


def run_anchor_subsets(rows, every: tuple[int, ...], survival_csv: Path) -> None:
    step = steps(read_survival_csv(survival_csv), 0.5)[(TAPE, PEAK)].step_pct
    records, ratios = [], {n: [] for n in every}
    for number, row in enumerate(rows, start=1):
        print(f"[anchor_subsets {number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        query_hashes, distinct = subset_ratios(clip_peaks(clip_samples(row.path)), step, every)
        for n in every:
            ratios[n].append(distinct[n] / query_hashes)
            records.append([row.path.as_posix(), row.distortion_type, f"{step:.3f}", n,
                            query_hashes, distinct[n], f"{distinct[n] / query_hashes:.3f}",
                            f"{distinct[n] * LOOKUP_MS_PER_1000_HASHES / 1000:.1f}"])
    out = REPORTS_DIR / f"{datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)}_speed_rescale_anchor_subsets.csv"
    write_csv(out, ["path", "distortion_type", "step_pct", "anchor_every", "query_hashes",
                    "distinct_hashes", "distinct_per_query_hash", "est_lookup_ms"], records)
    ms_by_n = {n: [float(r[7]) for r in records if r[3] == n] for n in every}
    lines = [f"step_source: {survival_csv.as_posix()} (tape peak r={step:.3f}%, "
             f"{len(speed_grid(step))} speeds)",
             f"anchor_subsets[{len(every)}]{{anchor_every,n,distinct_per_query_hash_med,"
             "distinct_per_query_hash_p90,est_lookup_ms_med,est_lookup_ms_p90}:"]
    lines += [f"  {n},{len(ratios[n])},{_q(ratios[n], 0.5):.2f},{_q(ratios[n], 0.9):.2f},"
              f"{_q(ms_by_n[n], 0.5):.0f},{_q(ms_by_n[n], 0.9):.0f}" for n in every]
    lines += [f"anchor_subsets_csv: {out.as_posix()}", "help[1]:",
              "  Run `.venv/bin/python scripts/measure_speed_rescale.py --anchor-subsets <n> ...`"]
    print("\n".join(lines))


def step_a_speed_errors(queries_csv: Path) -> list[tuple[str, str, float]]:
    """(path, distortion, |audio speed / SPEED_FACTOR − 1| in %) for sped-up
    in-catalogue clips whose audio film is right."""
    with queries_csv.open(newline="") as fh:
        return [(r["path"], r["distortion_type"],
                 abs(float(r["audio_speed"]) / SPEED_FACTOR - 1) * 100)
                for r in csv.DictReader(fh)
                if r["distortion_type"] in FAMILY_OF and r["in_catalogue"] == "true"
                and r["audio_film"] == r["film_id"] and r["audio_speed"]]


def no_undo_nets(conn, rows) -> list[tuple[str, str, str, float, float]]:
    """(path, distortion, family, speed, net survival) at s = 1.0 and s = SPEED_FACTOR."""
    film_s = film_durations(rows)
    out = []
    for number, row in enumerate(rows, start=1):
        print(f"[info_checks {number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        family = FAMILY_OF[row.distortion_type]
        samples = clip_samples(row.path)
        peaks = clip_peaks(samples)
        start = baseline_start(row.true_start_s, SPEED_FACTOR,
                               len(samples) / media.SAMPLE_RATE_HZ, film_s[row.film_id])
        for speed in (1.0, SPEED_FACTOR):
            measured = measure_speed(conn, peak_hashes(peaks, speed, family), speed, row,
                                     family, PEAK, 0.0, start, 0.0)
            out.append((row.path.as_posix(), row.distortion_type, family, speed, measured.net))
    return out


def run_info_checks(conn, rows, queries_csv: Path) -> None:
    nets = no_undo_nets(conn, rows)
    errors = step_a_speed_errors(queries_csv)
    records = [["no_undo_net", p, d, f, f"{s:.4f}", f"{v:.5f}"] for p, d, f, s, v in nets]
    records += [["step_a_speed_error_pct", p, d, FAMILY_OF[d], "", f"{v:.4f}"] for p, d, v in errors]
    out = REPORTS_DIR / f"{datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)}_speed_rescale_info_checks.csv"
    write_csv(out, ["check", "path", "distortion_type", "family", "speed", "value"], records)
    groups = sorted({(f, s) for _, _, f, s, _ in nets})
    lines = [f"no_undo[{len(groups)}]{{family,speed,n,net_med}}:"]
    for family, speed in groups:
        values = [v for _, _, f, s, v in nets if (f, s) == (family, speed)]
        lines.append(f"  {family},{speed:.4f},{len(values)},{_q(values, 0.5):.4f}")
    kinds = sorted({d for _, d, _ in errors})
    lines.append(f"step_a_speed_error[{len(kinds)}]{{distortion,n_film_correct,"
                 "abs_err_pct_med,abs_err_pct_p90,abs_err_pct_max}:")
    for kind in kinds:
        values = [v for _, d, v in errors if d == kind]
        lines.append(f"  {kind},{len(values)},{_q(values, 0.5):.3f},{_q(values, 0.9):.3f},"
                     f"{max(values):.3f}")
    lines += [f"queries_source: {queries_csv.as_posix()}", f"info_checks_csv: {out.as_posix()}",
              "help[1]:", "  Run `.venv/bin/python scripts/measure_speed_rescale.py --info-checks`"]
    print("\n".join(lines))


def _source(given: Path | None, pattern: str, flag: str) -> Path:
    path = given or newest_report(pattern)
    if path is None or not path.exists():
        print(f"error: no CSV for {flag} ({given or 'reports/' + pattern})")
        print(f"help[1]:\n  Pass {flag} <csv>")
        sys.exit(1)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    parser.add_argument("--db", default=index.DB_PATH, type=Path)
    parser.add_argument("--anchor-subsets", nargs="+", type=int, default=None, metavar="N")
    parser.add_argument("--survival-csv", type=Path, default=None)
    parser.add_argument("--info-checks", action="store_true")
    parser.add_argument("--queries-csv", type=Path, default=None)
    args = parser.parse_args()

    conn = index.open_db(args.db)
    rows = eligible_rows(args.manifest, args.split)
    if not args.anchor_subsets and not args.info_checks:
        run_measurement(args, conn, rows)
        return
    if args.anchor_subsets:
        survival_csv = _source(args.survival_csv, "*_speed_rescale.csv", "--survival-csv")
        run_anchor_subsets(rows, tuple(args.anchor_subsets), survival_csv)
    if args.info_checks:
        queries_csv = _source(args.queries_csv, f"*_{args.split}_queries.csv", "--queries-csv")
        run_info_checks(conn, rows, queries_csv)


if __name__ == "__main__":
    main()
