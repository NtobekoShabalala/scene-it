"""Command-line interface for Scene-It.

Currently supports one subcommand:

    sceneit query <clip> [--db PATH] [--threshold FLOAT]

Output follows the AXI format documented in AGENTS.md:
  stdout = data (the match result)
  stderr = nothing (progress is suppressed at CLI level)
  exit 0 = ok (including no-match)
  exit 1 = error
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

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


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sceneit",
        description="Find the source film of a short distorted clip.",
    )
    sub = parser.add_subparsers(dest="command")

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
    else:
        parser.print_help()
        sys.exit(2)
