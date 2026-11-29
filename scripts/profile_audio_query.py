#!/usr/bin/env python3
"""Profile the audio query path, stage by stage. Measure only.

Run from the project root:

    .venv/bin/python scripts/profile_audio_query.py --split dev --seed 1234
    .venv/bin/python scripts/profile_audio_query.py --cprofile <clip> [<clip> ...]

Each clip is timed on its first run, as `sceneit evaluate` does: first the
staged run (package functions called one by one, in step A's order (index.query_step_a)),
then index.query_step_a end-to-end. The end-to-end run comes second, so its SQLite
pages are slightly warm. One untimed warm-up on the first manifest row of
the split loads Python, numpy and ffmpeg; that clip is not profiled.

Stages: decode (ffmpeg), hash (STFT + peaks + hashes), lookup (one SELECT
per hash), build (build_matches), vote (71 grid speeds), fit (first fit +
refits), tight (count_tight_inliers). Writes one row per clip to
reports/<YYYY-MM-DD_HHMM>_audio_profile.csv and prints a summary to stdout.
"""
from __future__ import annotations

import argparse
import cProfile
import csv
import io
import pstats
import random
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from sceneit import evaluate, fingerprint, index, media, voting
from sceneit.config import DEFAULT_SEED

STAGES = ("decode", "hash", "lookup", "build", "vote", "fit", "tight")
REPORTS_DIR = Path("reports")
P90 = 0.9
MS_PER_S = 1000.0
ROWS_PER_SLOPE_UNIT = 1000  # scaling slopes are in ms per 1 000 rows
QUARTILES = 4
CPROFILE_TOP = 15
LOOKUP_SQL = "SELECT film_id, t_anchor FROM hashes WHERE hash = ?"
NOT_AVAILABLE = "n/a"

CSV_COLUMNS = (
    "path", "distortion_type", "in_catalogue", "query_hashes", "matched_rows", "films",
    "winner_rows", *(f"{s}_ms" for s in STAGES), "stages_ms", "query_index_ms", "same_result",
)


@dataclass
class ClipProfile:
    """Stage times (ms) and sizes for one clip."""

    path: str
    distortion_type: str
    in_catalogue: bool
    stage_ms: dict[str, float]
    query_hashes: int
    matched_rows: int = 0
    films: int = 0
    winner_rows: int = 0
    query_index_ms: float = 0.0
    same_result: bool = True

    @property
    def stages_ms(self) -> float:
        return sum(self.stage_ms.values())


# ---------------------------------------------------------------------------
# Summary helpers
# ---------------------------------------------------------------------------


def percentile(values: list[float], fraction: float) -> float:
    """Linear-interpolated percentile (numpy's default method)."""
    assert values, "percentile of an empty list"
    return float(np.percentile(values, fraction * 100))


def shares(totals: dict[str, float]) -> dict[str, float]:
    """Each stage's fraction of the summed time."""
    grand = sum(totals.values())
    assert grand > 0
    return {name: value / grand for name, value in totals.items()}


def slope_per_thousand(xs: list[float], ys: list[float]) -> float:
    """Least-squares slope of ys against xs, in y per 1 000 x."""
    slope, _ = np.polyfit(np.asarray(xs, dtype=float), np.asarray(ys, dtype=float), 1)
    return float(slope) * ROWS_PER_SLOPE_UNIT


# ---------------------------------------------------------------------------
# Staged query
# ---------------------------------------------------------------------------


class _Timer:
    def __init__(self) -> None:
        self.stage_ms: dict[str, float] = {}

    def run(self, stage: str, fn, *args):
        started = time.perf_counter()
        value = fn(*args)
        self.stage_ms[stage] = (time.perf_counter() - started) * MS_PER_S
        return value


def _lookup_columns(conn, query_hashes):
    """index._lookup_matches' loop, without build_matches (copied to time it)."""
    films, query_times, film_times, voters = [], [], [], []
    for hash_no, (hash_val, t_query) in enumerate(query_hashes):
        rows = conn.execute(LOOKUP_SQL, (hash_val,)).fetchall()
        for film_id, t_index in rows:
            films.append(film_id)
            query_times.append(t_query * index.HOP_S)
            film_times.append(t_index * index.HOP_S)
            voters.append(hash_no)
    return films, query_times, film_times, voters


def _vote_and_fit(timer: _Timer, matches):
    """Stages vote, fit and tight, as best_line and index.query_step_a do them."""
    votes, film, k, first_bin = timer.run("vote", voting._winner, matches)
    grid_speed = voting.SPEED_STEP_RATIO**k

    def fit():
        start, speed, kind, mask = voting._first_fit(matches, film, grid_speed, first_bin)
        if kind == voting.FIT_LINE:
            start, speed, _ = voting._refit_loop(matches, film, grid_speed, start, speed, mask)
        return start, speed, kind

    start, speed, kind = timer.run("fit", fit)
    line = voting.LineVote(matches.film_ids[film], start, speed, votes, kind)
    tight = timer.run(
        "tight", voting.count_tight_inliers, matches, line, index.TIGHT_INLIER_TOLERANCE_S
    )
    return line, tight, film


def staged_query(conn, clip: Path) -> tuple[dict[str, float], tuple | None, dict[str, int]]:
    """(stage ms, (film, start, speed, confidence) or None, sizes)."""
    timer = _Timer()
    chunks = timer.run("decode", lambda: list(media.audio_chunks(clip)))
    query_hashes = timer.run("hash", fingerprint._hashes_from_chunks, chunks)
    sizes = {"query_hashes": len(query_hashes)}
    if not query_hashes:
        return timer.stage_ms, None, sizes
    columns = timer.run("lookup", _lookup_columns, conn, query_hashes)
    matches = timer.run("build", voting.build_matches, *columns)
    sizes.update(matched_rows=len(matches), films=len(matches.film_ids))
    if len(matches) == 0:
        return timer.stage_ms, (None, 0.0, 1.0, 0.0), sizes
    line, tight, film = _vote_and_fit(timer, matches)
    sizes["winner_rows"] = int(np.count_nonzero(matches.film_index == film))
    return timer.stage_ms, (line.film_id, line.start_s, line.speed, tight / len(query_hashes)), sizes


def _result_key(result) -> tuple | None:
    if result is None:
        return None
    return (result.film_id, result.start_s, result.speed, result.confidence)


def profile_clip(conn, row: evaluate.ManifestRow) -> ClipProfile:
    stage_ms, staged, sizes = staged_query(conn, row.path)
    started = time.perf_counter()
    end_to_end = index.query_step_a(conn, row.path)
    query_index_ms = (time.perf_counter() - started) * MS_PER_S
    return ClipProfile(
        path=row.path.as_posix(),
        distortion_type=row.distortion_type,
        in_catalogue=row.in_catalogue,
        stage_ms=stage_ms,
        query_index_ms=query_index_ms,
        same_result=staged == _result_key(end_to_end),
        **sizes,
    )


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def _fmt(value: float | None, spec: str = ".1f") -> str:
    return NOT_AVAILABLE if value is None else format(value, spec)


def write_csv(profiles: list[ClipProfile], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for p in profiles:
            writer.writerow([
                p.path, p.distortion_type, "true" if p.in_catalogue else "false",
                p.query_hashes, p.matched_rows, p.films, p.winner_rows,
                *(_fmt(p.stage_ms.get(s), ".2f") if s in p.stage_ms else "" for s in STAGES),
                f"{p.stages_ms:.2f}", f"{p.query_index_ms:.2f}",
                "true" if p.same_result else "false",
            ])


def _stage_lines(name: str, profiles: list[ClipProfile]) -> list[str]:
    totals = {s: sum(p.stage_ms.get(s, 0.0) for p in profiles) for s in STAGES}
    share = shares(totals)
    lines = [f"{name}[{len(STAGES) + 1}]{{stage,median_ms,p90_ms,share}}: n={len(profiles)}"]
    for s in STAGES:
        values = [p.stage_ms.get(s, 0.0) for p in profiles]
        lines.append(
            f"  {s},{_fmt(statistics.median(values))},{_fmt(percentile(values, P90))},{share[s]:.3f}"
        )
    stage_sums = [p.stages_ms for p in profiles]
    lines.append(
        f"  all_stages,{_fmt(statistics.median(stage_sums))},{_fmt(percentile(stage_sums, P90))},1.000"
    )
    return lines


def _by_distortion_lines(profiles: list[ClipProfile]) -> list[str]:
    names = evaluate.ordered_distortions(p.distortion_type for p in profiles)
    lines = [f"stages_by_distortion[{len(names)}]{{distortion,n,"
             + ",".join(f"{s}_med/p90" for s in STAGES) + "}:"]
    for name in names:
        group = [p for p in profiles if p.distortion_type == name]
        cells = []
        for s in STAGES:
            values = [p.stage_ms.get(s, 0.0) for p in group]
            cells.append(f"{statistics.median(values):.0f}/{percentile(values, P90):.0f}")
        lines.append(f"  {name},{len(group)},{','.join(cells)}")
    return lines


def _scaling_lines(profiles: list[ClipProfile]) -> list[str]:
    pairs = (
        ("lookup", "query_hashes"), ("lookup", "matched_rows"), ("build", "matched_rows"),
        ("vote", "matched_rows"), ("fit", "winner_rows"), ("tight", "matched_rows"),
    )
    lines = [f"scaling[{len(pairs)}]{{stage,against,ms_per_1000,quartile_medians_ms}}:"]
    for stage, size in pairs:
        xs = [getattr(p, size) for p in profiles]
        ys = [p.stage_ms.get(stage, 0.0) for p in profiles]
        ordered = sorted(zip(xs, ys))
        quarter = len(ordered) / QUARTILES
        medians = []
        for q in range(QUARTILES):
            part = ordered[round(q * quarter):round((q + 1) * quarter)]
            medians.append(
                f"{statistics.median(x for x, _ in part):.0f}->{statistics.median(y for _, y in part):.0f}"
            )
        lines.append(f"  {stage},{size},{slope_per_thousand(xs, ys):.2f},{' '.join(medians)}")
    return lines


def _query_plan_lines(conn) -> list[str]:
    plan = conn.execute("EXPLAIN QUERY PLAN " + LOOKUP_SQL, (0,)).fetchall()
    uses_index = any("idx_hash" in str(row[-1]) for row in plan)
    lines = [f"query_plan[{len(plan)}]{{detail}}:"]
    lines += [f"  {row[-1]}" for row in plan]
    lines.append(f"uses_idx_hash: {'true' if uses_index else 'false'}")
    return lines


def summary(profiles: list[ClipProfile], conn, csv_path: Path) -> str:
    timed = [p for p in profiles if p.matched_rows > 0]
    lines = [f"profile: clips={len(profiles)} with_matches={len(timed)}"]
    lines += _stage_lines("stages", timed)
    lines += _by_distortion_lines(timed)
    lines += _scaling_lines(timed)
    lines += _query_plan_lines(conn)
    end_to_end = [p.query_index_ms for p in timed]
    lines += [
        "totals:",
        f"  stages_ms_median: {statistics.median(p.stages_ms for p in timed):.1f}",
        f"  query_index_ms_median: {statistics.median(end_to_end):.1f}",
        f"  query_index_ms_p90: {percentile(end_to_end, P90):.1f}",
        f"  same_result: {sum(p.same_result for p in profiles)}/{len(profiles)}",
        f"  profile_csv: {csv_path.as_posix()}",
        "help[1]:",
        "  Run `.venv/bin/python scripts/profile_audio_query.py --cprofile <clip>`",
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _sample(rows, limit: int | None, seed: int):
    if limit is None:
        return rows
    rng = random.Random(seed)
    chosen = []
    for name in evaluate.ordered_distortions(r.distortion_type for r in rows):
        group = [r for r in rows if r.distortion_type == name]
        chosen += rng.sample(group, min(limit, len(group)))
    order = {r.path: i for i, r in enumerate(rows)}
    return sorted(chosen, key=lambda r: order[r.path])


def run_cprofile(conn, clips: list[Path]) -> None:
    for clip in clips:
        profiler = cProfile.Profile()
        profiler.runcall(index.query_step_a, conn, clip)
        out = io.StringIO()
        pstats.Stats(profiler, stream=out).sort_stats("cumulative").print_stats(CPROFILE_TOP)
        print(f"cprofile: {clip}")
        print(out.getvalue())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    parser.add_argument("--db", default=index.DB_PATH, type=Path)
    parser.add_argument("--limit-per-distortion", type=int, default=None)
    parser.add_argument("--cprofile", nargs="+", type=Path, default=None)
    args = parser.parse_args()

    conn = index.open_db(args.db)
    if args.cprofile:
        run_cprofile(conn, args.cprofile)
        return
    rows = evaluate.load_manifest(args.manifest, args.split)
    warm_up, rows = rows[0], rows[1:]
    index.query_step_a(conn, warm_up.path)  # loads Python, numpy, ffmpeg; not profiled
    rows = _sample(rows, args.limit_per_distortion, args.seed)
    profiles = []
    for number, row in enumerate(rows, start=1):
        print(f"[{number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        profiles.append(profile_clip(conn, row))
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    csv_path = REPORTS_DIR / f"{stamp}_audio_profile.csv"
    write_csv(profiles, csv_path)
    print(f"warm_up_clip: {warm_up.path.as_posix()} (not profiled)")
    print(summary(profiles, conn, csv_path), end="")


if __name__ == "__main__":
    main()
