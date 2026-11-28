"""Command-line interface for Scene-It.

Subcommands:

    sceneit query <clip> [--db PATH] [--threshold FLOAT]
    sceneit evaluate --split {dev,test} [--milestone] [--seed N] [--db PATH]
                     [--manifest PATH] [--threshold FLOAT]

Output follows the AXI format documented in AGENTS.md:
  stdout = data (the match result)
  stderr = nothing (progress is suppressed at CLI level)
  exit 0 = ok (including no-match)
  exit 1 = error
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import date
from pathlib import Path

import numpy as np

from sceneit import evaluate
from sceneit.config import DEFAULT_SEED
from sceneit.index import CONFIDENCE_THRESHOLD, DB_PATH, QueryResult, query_index, open_db
from sceneit.ingest import film_duration


def _query(args: argparse.Namespace) -> int:
    """Run the query subcommand.  Returns an exit code."""
    clip = Path(args.clip)
    if not clip.exists():
        print(f"error: clip not found: {clip}", file=sys.stdout)
        print("help[1]:", file=sys.stdout)
        print(f"  Provide a valid clip path", file=sys.stdout)
        return 1

    # Clip duration for the header line.
    try:
        duration = film_duration(clip)
    except Exception as exc:
        print(f"error: cannot probe {clip.name}: {exc}", file=sys.stdout)
        print("help[1]:", file=sys.stdout)
        print("  Check that ffprobe is installed", file=sys.stdout)
        return 1

    db_path = Path(args.db)
    threshold = float(args.threshold)

    try:
        conn = open_db(db_path, create=False)
    except FileNotFoundError:
        print(f"error: index not found at {db_path}", file=sys.stdout)
        print("help[1]:", file=sys.stdout)
        print("  Run `scripts/build_index.py` to build the audio index", file=sys.stdout)
        return 1

    try:
        result: QueryResult | None = query_index(conn, clip)
    except Exception as exc:
        print(f"error: query failed: {exc}", file=sys.stdout)
        print("help[1]:", file=sys.stdout)
        print("  Run `sceneit evaluate --split dev`", file=sys.stdout)
        return 1
    finally:
        conn.close()

    print(f"query: {clip.name} ({duration:.1f} s)")

    if result is None:
        # Clip has no audio — no hashes at all.
        print(f"matches: 0 (best confidence n/a, threshold {threshold})")
        print("help[1]:")
        print("  Run `sceneit evaluate --split dev`")
    elif result.confidence >= threshold:
        print("matches: 1")
        print(f"film_id: {result.film_id}")
        print(f"start_s: {result.start_s:.3f}")
        print(f"confidence: {result.confidence:.4f} (threshold {threshold})")
        print("paths: audio=hit video=miss")
        print("help[1]:")
        print("  Run `sceneit evaluate --split dev`")
    else:
        # Below threshold: report best confidence so the caller can judge.
        print(f"matches: 0 (best confidence {result.confidence:.4f}, threshold {threshold})")
        print("help[1]:")
        print("  Run `sceneit evaluate --split dev`")

    return 0


def _print_error(message: str, fix: str) -> int:
    """Print an AXI error with one help line; return exit code 1."""
    print(f"error: {message}")
    print("help[1]:")
    print(f"  {fix}")
    return 1


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)


def _evaluate_input_error(args: argparse.Namespace) -> int | None:
    """Return exit code 1 (after printing why) if evaluate cannot start."""
    if args.split == "test" and not args.milestone:
        return _print_error(
            "test split is reported only at milestones",
            "Run `sceneit evaluate --split test --milestone`",
        )
    if not Path(args.manifest).exists():
        return _print_error(
            f"manifest not found at {args.manifest}",
            "Run `scripts/build_clips.py` then `scripts/apply_distortions.py`",
        )
    if not Path(args.db).exists():
        return _print_error(
            f"index not found at {args.db}",
            "Run `scripts/build_index.py` to build the audio index",
        )
    return None


def _evaluate(args: argparse.Namespace) -> int:
    """Run the evaluate subcommand.  Returns an exit code."""
    input_error = _evaluate_input_error(args)
    if input_error is not None:
        return input_error
    db_path = Path(args.db)
    rows = evaluate.load_manifest(args.manifest, args.split)
    if not rows:
        return _print_error(
            f"queries: 0 in split={args.split} of {args.manifest}",
            "Run `scripts/apply_distortions.py` to populate the manifest",
        )

    _seed_everything(args.seed)
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    conn = open_db(db_path, create=False)
    try:
        records = evaluate.run_queries(conn, rows, film_audio)
    finally:
        conn.close()

    csv_path = evaluate.queries_csv_path(args.split, date.today().isoformat())
    evaluate.write_queries_csv(records, csv_path)
    print(evaluate.format_report(
        args.split, args.seed, args.threshold, records,
        evaluate.index_size_mb(db_path), csv_path,
    ), end="")
    return 0


def _add_evaluate_parser(sub: argparse._SubParsersAction) -> None:
    e = sub.add_parser("evaluate", help="Run every manifest query in a split.")
    e.add_argument("--split", required=True, choices=["dev", "test"])
    e.add_argument(
        "--milestone",
        action="store_true",
        help="Required with --split test: test numbers are reported at milestones only.",
    )
    e.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"(default: {DEFAULT_SEED})")
    e.add_argument("--db", default=str(DB_PATH), help=f"(default: {DB_PATH})")
    e.add_argument(
        "--manifest",
        default=str(evaluate.MANIFEST_PATH),
        help=f"(default: {evaluate.MANIFEST_PATH})",
    )
    e.add_argument(
        "--threshold",
        default=CONFIDENCE_THRESHOLD,
        type=float,
        help=f"(default: {CONFIDENCE_THRESHOLD})",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sceneit",
        description="Find the source film of a short distorted clip.",
    )
    sub = parser.add_subparsers(dest="command")
    _add_evaluate_parser(sub)

    q = sub.add_parser("query", help="Query the audio index with a clip.")
    q.add_argument("clip", help="Path to the query clip.")
    q.add_argument(
        "--db",
        default=str(DB_PATH),
        help=f"Path to the audio index database (default: {DB_PATH}).",
    )
    q.add_argument(
        "--threshold",
        default=CONFIDENCE_THRESHOLD,
        type=float,
        help=f"Confidence threshold for a match (default: {CONFIDENCE_THRESHOLD}).",
    )

    args = parser.parse_args()

    if args.command == "query":
        sys.exit(_query(args))
    elif args.command == "evaluate":
        sys.exit(_evaluate(args))
    else:
        parser.print_help()
        sys.exit(2)
