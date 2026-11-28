#!/usr/bin/env python3
"""Build the audio hash index from the 7 catalogue films.

Run from the project root:

    .venv/bin/python scripts/build_index.py

Writes data/audio_index.db.  Refuses to overwrite an existing index without
--rebuild.  Progress and timing are printed to stderr; the final summary line
goes to stderr.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from sceneit.index import DB_PATH, build_film_index, open_db

# Same 7 indexed films as build_clips.py.
_INDEXED_FILMS = [
    "big_buck_bunny",
    "cosmos_laundromat",
    "tears_of_steel",
    "felix_busts_a_bubble",
    "one_week",
    "the_immigrant",
    "the_skeleton_dance",
]

RAW_DIR = Path("data/raw")


def _raw_path(film_id: str) -> Path:
    for ext in (".mp4", ".mpg"):
        p = RAW_DIR / f"{film_id}{ext}"
        if p.exists():
            return p
    raise FileNotFoundError(
        f"No raw film found for {film_id!r} in {RAW_DIR}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Delete the existing index before rebuilding.",
    )
    parser.add_argument(
        "--db",
        default=DB_PATH,
        type=Path,
        help=f"Path to the SQLite database (default: {DB_PATH}).",
    )
    args = parser.parse_args()

    if args.db.exists():
        if not args.rebuild:
            print(
                f"error: {args.db} already exists. Use --rebuild to overwrite.",
                file=sys.stderr,
            )
            sys.exit(1)
        args.db.unlink()
        print(f"rebuild: deleted {args.db}", file=sys.stderr)

    conn = open_db(args.db, create=True)

    total_hashes = 0
    wall_start = time.monotonic()

    for film_id in _INDEXED_FILMS:
        raw = _raw_path(film_id)
        t0 = time.monotonic()
        n = build_film_index(conn, film_id, raw)
        elapsed = time.monotonic() - t0
        total_hashes += n
        print(
            f"film: {film_id}  hashes={n}  time={elapsed:.1f}s",
            file=sys.stderr,
        )

    conn.close()

    total_elapsed = time.monotonic() - wall_start
    db_mb = args.db.stat().st_size / 1_048_576

    print(
        f"total: films={len(_INDEXED_FILMS)}  hashes={total_hashes}"
        f"  size={db_mb:.1f}MB  time={total_elapsed:.1f}s",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
