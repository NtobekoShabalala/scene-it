#!/usr/bin/env python3
"""Build the video hash index from the indexed catalogue films.

Run from the project root:

    .venv/bin/python scripts/build_video_index.py

Writes data/video_index.db. Refuses to overwrite an existing index without
--rebuild. Per-film progress (frames, hashes, flat frames skipped, time) and
the final total go to stderr.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from sceneit.evaluate import index_size_mb
from sceneit.ingest import INDEXED_FILMS, raw_film_path
from sceneit.video_index import VIDEO_DB_PATH, build_film_video_index, open_video_db


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Delete the existing index before rebuilding.",
    )
    parser.add_argument(
        "--db",
        default=VIDEO_DB_PATH,
        type=Path,
        help=f"Path to the SQLite database (default: {VIDEO_DB_PATH}).",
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

    conn = open_video_db(args.db, create=True)
    total_frames = total_hashes = total_flat = 0
    wall_start = time.monotonic()

    for film_id in INDEXED_FILMS:
        t0 = time.monotonic()
        stats = build_film_video_index(conn, film_id, raw_film_path(film_id))
        total_frames += stats.frames
        total_hashes += stats.hashes
        total_flat += stats.flat_frames
        print(
            f"film: {film_id}  frames={stats.frames}  hashes={stats.hashes}"
            f"  flat_skipped={stats.flat_frames}  time={time.monotonic() - t0:.1f}s",
            file=sys.stderr,
        )

    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    print(
        f"total: films={len(INDEXED_FILMS)}  frames={total_frames}"
        f"  hashes={total_hashes}  flat_skipped={total_flat}"
        f"  size={index_size_mb(args.db):.1f}MB"
        f"  time={time.monotonic() - wall_start:.1f}s",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
