#!/usr/bin/env python3
"""Speed step B1a: measure the speed search pass (sceneit.speed_search) on dev.

Run from the project root:

    caffeinate -i .venv/bin/python scripts/measure_speed_search.py [--split dev] [--seed 1234] [--survival-csv <csv>]

For every clip of the split that has audio (every distortion, in and out of
catalogue) it runs search_speeds with real lookups and real timing. It
records the top 5 (speed, score, film, hashes at that speed), the true speed
(evaluate.true_speed) and the rank of the first entry with the true film and
a speed within one grid step of the true speed. The grid step is recomputed
from the B0 survival CSV with scripts/measure_speed_rescale.py's own step
rule. Each clip's distinct hashes are also looked up once batched and once
per hash, in alternating order, to compare the two.

Writes reports/<stamp>_speed_search.csv (one row per clip) and
reports/<stamp>_speed_search_speeds.csv (one row per clip and grid speed).
Nothing is seeded at random; --seed is recorded for the log.
Not imported by the package.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

import measure_speed_rescale as b0
from sceneit import evaluate, fingerprint, index, media
from sceneit.config import DEFAULT_SEED
from sceneit.fingerprint import clip_peaks, clip_samples
from sceneit.speed_search import TAPE, TAPE_STEP_PCT, SpeedCandidate, search_hashes, search_speeds, speed_grid

REPORTS_DIR = Path("reports")

# Entries kept per clip, and the ranks reported. Set by the task.
TOP_N = 5
RANKS_REPORTED = (1, 2, 5)

# The distortion step B targets.
TARGET = "speed125"
RESOUND = "resound"
CLEAN = "clean"

# Batch sizes compared for the lookup: index.LOOKUP_BATCH against per hash.
PER_HASH_BATCH = 1

P90 = 0.9

# speed_search.TAPE_STEP_PCT is logged to this many decimals.
STEP_DECIMALS = 5


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------


def is_truth(candidate: SpeedCandidate, film_id: str, true_speed: float, step_pct: float) -> bool:
    """True film, and a speed within one grid step of the true speed."""
    one_step = math.log(1 + step_pct / 100)
    return candidate.film_id == film_id and \
        abs(math.log(candidate.speed / true_speed)) <= one_step * (1 + 1e-9)


def rank_of_truth(candidates, film_id, true_speed, step_pct, limit=None) -> int | None:
    """1-based rank of the first true entry within the first `limit`; None if none."""
    for rank, candidate in enumerate(candidates[:limit], start=1):
        if is_truth(candidate, film_id, true_speed, step_pct):
            return rank
    return None


def votes_per_hash(candidate: SpeedCandidate) -> float:
    return candidate.score / candidate.hashes if candidate.hashes else 0.0


def by_votes_per_hash(candidates: list[SpeedCandidate]) -> list[SpeedCandidate]:
    """Information only: ranked by votes / hashes, same tie-break after it."""
    return sorted(candidates, key=lambda c: (-votes_per_hash(c), c.film_id or "", abs(c.k), c.k))


def is_in_group(distortion_type: str, part: str) -> bool:
    return part in distortion_type.split(evaluate.STACK_SEPARATOR)


# ---------------------------------------------------------------------------
# Per clip
# ---------------------------------------------------------------------------


def time_lookups(conn, values: np.ndarray, batched_first: bool) -> dict[str, float]:
    """ms of the same lookup batched and per hash; the order alternates per clip."""
    order = [index.LOOKUP_BATCH, PER_HASH_BATCH]
    if not batched_first:
        order.reverse()
    ms, results = {}, {}
    for batch in order:
        started = time.perf_counter()
        results[batch] = index.lookup_hash_rows(conn, values, batch)
        ms[batch] = (time.perf_counter() - started) * 1000.0
    a, b = results[index.LOOKUP_BATCH], results[PER_HASH_BATCH]
    assert np.array_equal(a.hash, b.hash) and np.array_equal(a.t_anchor, b.t_anchor)
    assert np.array_equal(a.film_id, b.film_id)
    return {"batched": ms[index.LOOKUP_BATCH], "per_hash": ms[PER_HASH_BATCH]}


def measure_clip(conn, row, step_pct: float, number: int) -> tuple[dict, list[list]] | None:
    started = time.perf_counter()
    search = search_speeds(conn, row.path, step_pct)
    search_ms = (time.perf_counter() - started) * 1000.0
    if search is None:
        return None
    peaks = clip_peaks(clip_samples(row.path))
    values = np.concatenate([h.values for h in search_hashes(peaks, step_pct)])
    lookup_ms = time_lookups(conn, values, batched_first=number % 2 == 0)
    true_speed = evaluate.true_speed(row.distortion_type)
    film = row.film_id if row.in_catalogue else None
    cands = search.candidates
    record = {
        "path": row.path.as_posix(), "film_id": row.film_id,
        "distortion_type": row.distortion_type, "in_catalogue": row.in_catalogue,
        "true_speed": true_speed,
        "rank_top5": rank_of_truth(cands, film, true_speed, step_pct, TOP_N),
        "rank_all": rank_of_truth(cands, film, true_speed, step_pct),
        "rank_norm_top5": rank_of_truth(by_votes_per_hash(cands), film, true_speed, step_pct, TOP_N),
        "top": cands[:TOP_N],
        "query_hashes": len(fingerprint.compute_hashes(peaks)),
        "lookups": search.distinct_hashes, "hash_entries": search.hash_entries,
        "search_ms": search_ms, "stage_ms": search.stage_ms,
        "lookup_batched_ms": lookup_ms["batched"], "lookup_per_hash_ms": lookup_ms["per_hash"],
    }
    speeds = [[record["path"], c.k, f"{c.speed:.6f}", c.hashes, c.score, c.film_id or "",
               "" if c.start_s is None else f"{c.start_s:.3f}"] for c in cands]
    return record, speeds


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

# decode includes the whole-clip peak extraction (fingerprint.decode_clip_audio).
STAGES = ("decode", "hash", "lookup", "vote")


def clip_header() -> list[str]:
    tops = [f"top{i}_{c}" for i in range(1, TOP_N + 1) for c in ("speed", "score", "film", "hashes")]
    return (["path", "film_id", "distortion_type", "in_catalogue", "true_speed",
             "rank_top5", "rank_all", "rank_norm_top5"] + tops
            + ["query_hashes", "lookups", "hash_entries", "search_ms"]
            + [f"{s}_ms" for s in STAGES] + ["lookup_batched_ms", "lookup_per_hash_ms"])


def _blank(value) -> str:
    return "" if value is None else str(value)


def clip_csv_row(r: dict) -> list:
    tops = []
    for i in range(TOP_N):
        c = r["top"][i] if i < len(r["top"]) else None
        tops += ["", "", "", ""] if c is None else \
            [f"{c.speed:.6f}", c.score, c.film_id or "", c.hashes]
    return ([r["path"], r["film_id"], r["distortion_type"], str(r["in_catalogue"]).lower(),
             f"{r['true_speed']:.4f}", _blank(r["rank_top5"]), _blank(r["rank_all"]),
             _blank(r["rank_norm_top5"])] + tops
            + [r["query_hashes"], r["lookups"], r["hash_entries"], f"{r['search_ms']:.1f}"]
            + [f"{r['stage_ms'][s]:.1f}" for s in STAGES]
            + [f"{r['lookup_batched_ms']:.1f}", f"{r['lookup_per_hash_ms']:.1f}"])


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def _q(values, fraction: float) -> str:
    return f"{np.percentile(values, fraction * 100):.1f}" if len(values) else "n/a"


def _within(records, rank_key: str, limit: int) -> evaluate.Proportion:
    hits = sum(1 for r in records if r[rank_key] is not None and r[rank_key] <= limit)
    return evaluate.Proportion(hits, len(records))


def _top_score(r: dict, i: int = 0) -> int:
    return r["top"][i].score if len(r["top"]) > i else 0


def rank_table(records: list[dict]) -> list[str]:
    kinds = evaluate.ordered_distortions({r["distortion_type"] for r in records})
    lines = [f"truth_rank[{len(kinds)}]{{distortion,n,top1,top2,top5,top1_score_med}}:"]
    for kind in kinds:
        group = [r for r in records if r["distortion_type"] == kind and r["in_catalogue"]]
        if not group:
            continue
        cells = [evaluate.format_proportion(_within(group, "rank_top5", k)) for k in RANKS_REPORTED]
        lines.append(f"  {kind},{len(group)},{','.join(cells)},"
                     f"{_q([_top_score(r) for r in group], 0.5)}")
    return lines


def target_lines(records: list[dict]) -> list[str]:
    group = [r for r in records if r["distortion_type"] == TARGET and r["in_catalogue"]]
    if not group:
        return [f"{TARGET}: 0 clips"]
    lines = [f"{TARGET}[{2}]{{ranked_by,n,top1,top2,top5}}:"]
    for label, key in (("votes", "rank_top5"), ("votes_per_hash_info", "rank_norm_top5")):
        cells = [evaluate.format_proportion(_within(group, key, k)) for k in RANKS_REPORTED]
        lines.append(f"  {label},{len(group)},{','.join(cells)}")
    found = [r for r in group if r["rank_top5"] is not None]
    true_scores = [r["top"][r["rank_top5"] - 1].score for r in found]
    lines += [
        f"{TARGET}_score_med: rank1={_q([_top_score(r, 0) for r in group], 0.5)} "
        f"rank3={_q([_top_score(r, 2) for r in group], 0.5)} "
        f"true_entry={_q(true_scores, 0.5)} (n={len(found)})",
        f"{TARGET}_true_entry_score_min: {min(true_scores) if true_scores else 'n/a'}",
        f"{TARGET}_rank_all_med: {_q([r['rank_all'] for r in group if r['rank_all']], 0.5)} "
        f"(found anywhere {sum(1 for r in group if r['rank_all'])}/{len(group)})",
    ]
    return lines


def noise_lines(records: list[dict]) -> list[str]:
    groups = [
        ("negatives", [r for r in records if not r["in_catalogue"]]),
        ("resound", [r for r in records if r["in_catalogue"]
                     and is_in_group(r["distortion_type"], RESOUND)]),
        ("clean", [r for r in records if r["in_catalogue"] and r["distortion_type"] == CLEAN]),
    ]
    lines = [f"top_score[{len(groups)}]{{group,n,med,p90,max}}:"]
    for name, group in groups:
        scores = [_top_score(r) for r in group]
        lines.append(f"  {name},{len(group)},{_q(scores, 0.5)},{_q(scores, P90)},"
                     f"{max(scores) if scores else 'n/a'}")
    clean = groups[2][1]
    ranks = [r["rank_all"] for r in clean]
    at_one = sum(1 for x in ranks if x == 1)
    lines.append(f"clean_speed1_rank: rank1={at_one}/{len(clean)} "
                 f"med={_q([x for x in ranks if x], 0.5)} max={max([x for x in ranks if x], default='n/a')} "
                 f"missing={sum(1 for x in ranks if x is None)}")
    return lines


def latency_lines(records: list[dict]) -> list[str]:
    ratio = [r["lookups"] / r["query_hashes"] for r in records if r["query_hashes"]]
    lines = [
        f"search_ms: med={_q([r['search_ms'] for r in records], 0.5)} "
        f"p90={_q([r['search_ms'] for r in records], P90)} n={len(records)}",
        f"lookups_per_clip: med={_q([r['lookups'] for r in records], 0.5)} "
        f"p90={_q([r['lookups'] for r in records], P90)}",
        f"distinct_per_query_hash: med={_q(ratio, 0.5)} p90={_q(ratio, P90)} "
        f"(B0 estimate 2.55 / 4.10)",
        f"lookup_ms: batched_med={_q([r['lookup_batched_ms'] for r in records], 0.5)} "
        f"per_hash_med={_q([r['lookup_per_hash_ms'] for r in records], 0.5)} "
        f"batch={index.LOOKUP_BATCH}",
        "stage_ms_med: " + " ".join(
            f"{s}={_q([r['stage_ms'][s] for r in records], 0.5)}" for s in STAGES),
    ]
    return lines


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def eligible_rows(manifest: Path, split: str) -> list[evaluate.ManifestRow]:
    return [r for r in evaluate.load_manifest(manifest, split) if media.has_audio(r.path)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=["dev"])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    parser.add_argument("--db", default=index.DB_PATH, type=Path)
    parser.add_argument("--survival-csv", type=Path, default=None)
    args = parser.parse_args()

    survival_csv = b0._source(args.survival_csv, "*_speed_rescale.csv", "--survival-csv")
    step_pct = b0.steps(b0.read_survival_csv(survival_csv), 0.5)[(TAPE, b0.PEAK)].step_pct
    if round(step_pct, STEP_DECIMALS) != TAPE_STEP_PCT:
        print(f"error: step from {survival_csv.as_posix()} is {step_pct:.7f}%, "
              f"speed_search.TAPE_STEP_PCT is {TAPE_STEP_PCT}%")
        print("help[1]:\n  Update TAPE_STEP_PCT (and its comment) or pass the B0 CSV it came from")
        sys.exit(1)
    conn = index.open_db(args.db)
    rows = eligible_rows(args.manifest, args.split)

    records, speeds = [], []
    for number, row in enumerate(rows, start=1):
        print(f"[speed_search {number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        measured = measure_clip(conn, row, step_pct, number)
        if measured is not None:
            records.append(measured[0])
            speeds += measured[1]

    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    clip_csv = REPORTS_DIR / f"{stamp}_speed_search.csv"
    speeds_csv = REPORTS_DIR / f"{stamp}_speed_search_speeds.csv"
    b0.write_csv(clip_csv, clip_header(), [clip_csv_row(r) for r in records])
    b0.write_csv(speeds_csv, ["path", "k", "speed", "hashes", "score", "film_id", "start_s"], speeds)

    lines = [f"speed_search: split={args.split} seed={args.seed} clips={len(records)} "
             f"(no peaks: {len(rows) - len(records)})",
             f"step_source: {survival_csv.as_posix()} (tape peak r={step_pct:.5f}%, "
             f"{len(speed_grid(step_pct))} speeds)"]
    lines += target_lines(records) + rank_table(records) + noise_lines(records)
    lines += latency_lines(records)
    lines += [f"clips_csv: {clip_csv.as_posix()}", f"speeds_csv: {speeds_csv.as_posix()}",
              "help[1]:", "  Run `caffeinate -i .venv/bin/python scripts/measure_speed_search.py --split dev`"]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
