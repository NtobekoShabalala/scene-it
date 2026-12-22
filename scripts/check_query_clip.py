#!/usr/bin/env python3
"""Task Q-1 check: query.query_clip gives the decision an evaluate CSV gives.

Run from the project root:

    .venv/bin/python scripts/check_query_clip.py <dev_queries_csv> --seed 1234

Draws dev clips by seed: one per distortion for the positives and one per
distortion for the negatives, then more at random up to CLIP_COUNT. Each is
queried with query_clip on the real indexes, and its fused film, start (to
START_DECIMALS, as the CSV stores it) and branch are compared with
evaluate.fused_answer on the CSV row. Thresholds are the defaults. Dev only.
A CSV from before task MS-2 is refused: it was decided by another rule, so it
cannot match live answers.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from sceneit import evaluate, fusion, query
from sceneit.config import DEFAULT_SEED
from sceneit.index import DB_PATH, open_db
from sceneit.video_index import VIDEO_DB_PATH, open_video_db

CLIP_COUNT = 20   # set by the task
START_DECIMALS = 3
SPLIT = "dev"


def draw(records: list[evaluate.QueryRecord], count: int, seed: int) -> list:
    """count records: one per (in_catalogue, distortion), the rest at random."""
    rng = np.random.default_rng(seed)
    ordered = sorted(records, key=lambda r: r.row.path.as_posix())
    shuffled = [ordered[i] for i in rng.permutation(len(ordered))]
    first_of_group: dict[tuple[bool, str], evaluate.QueryRecord] = {}
    for r in shuffled:
        first_of_group.setdefault((r.row.in_catalogue, r.row.distortion_type), r)
    picked = list(first_of_group.values())
    assert len(picked) <= count, f"{len(picked)} groups do not fit in {count} clips"
    rest = [r for r in shuffled if r not in picked]
    return sorted(picked + rest[:count - len(picked)], key=lambda r: r.row.path.as_posix())


def _key(film: str | None, start_s: float | None, branch: str) -> tuple:
    return film, None if start_s is None else round(start_s, START_DECIMALS), branch


def csv_decision(record: evaluate.QueryRecord) -> tuple:
    fused = evaluate.fused_answer(record, fusion.DEFAULT_THRESHOLDS)
    return _key(fused.film, fused.start_s, fused.branch)


def live_decision(answer: query.ClipAnswer) -> tuple:
    return _key(answer.fused.film_id, answer.fused.start_s, answer.fused.branch)


def _text(decision: tuple) -> str:
    return "/".join("-" if part is None else str(part) for part in decision)


def format_report(compared: list[tuple[evaluate.QueryRecord, tuple, tuple]], seed: int) -> str:
    """compared: (record, CSV decision, query_clip decision)."""
    same = sum(expected == got for _, expected, got in compared)
    lines = [f"seed: {seed}", f"identical: {same}/{len(compared)}",
             f"clips[{len(compared)}]{{clip,in_catalogue,csv,query_clip,same}}:"]
    lines += [f"  {r.row.path.name},{str(r.row.in_catalogue).lower()},{_text(expected)},"
              f"{_text(got)},{'yes' if expected == got else 'NO'}"
              for r, expected, got in compared]
    lines += ["help[1]:", "  Run `sceneit query <clip>`"]
    return "\n".join(lines) + "\n"


def run(records: list[evaluate.QueryRecord]) -> list[tuple]:
    audio_conn = open_db(DB_PATH, create=False)
    video_conn = open_video_db(VIDEO_DB_PATH, create=False)
    try:
        compared = []
        for r in records:
            print(r.row.path.name, file=sys.stderr)
            answer = query.query_clip(r.row.path, audio_conn, video_conn)
            compared.append((r, csv_decision(r), live_decision(answer)))
        return compared
    finally:
        audio_conn.close()
        video_conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    try:
        evaluate.csv_rule(args.queries_csv, only=evaluate.ALL_LINES_RULE)
        rows = evaluate.load_manifest(evaluate.MANIFEST_PATH, SPLIT)
        film_audio = evaluate.source_has_audio(row.film_id for row in rows)
        records = evaluate.read_queries_csv(args.queries_csv, rows, film_audio)
        compared = run(draw(records, CLIP_COUNT, args.seed))
    except (OSError, AssertionError, KeyError, ValueError, query.ClipError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Run `sceneit evaluate --split dev --seed 1234` and pass its queries CSV")
        return 1
    print(format_report(compared, args.seed), end="")
    return 0 if all(expected == got for _, expected, got in compared) else 1


if __name__ == "__main__":
    sys.exit(main())
