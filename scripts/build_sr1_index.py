#!/usr/bin/env python3
"""V4's scratch index: portrait windows with the shape of layout A (task SR-1).

Run from the project root (about 3 minutes):

    caffeinate -i .venv/bin/python scripts/build_sr1_index.py

Writes data/sr1/video_index_a.db, in the normal schema, so the unchanged matcher can
read it. data/*.db are not touched. Two differences from today's index:
- windows are 36 px wide instead of 40 (layout A shows 602x1184 of a 9:16 clip);
- they start every 2 px instead of 4. A centred 36 px window would otherwise be 2 px
  off for four films, and V4 could look bad for that reason alone.
Portrait queries only read windows, so no whole-frame hashes are stored.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import realworld_plan as rp  # noqa: E402  (sibling scripts)
import sr1_manifest as sm  # noqa: E402
import sr1_screens as ss  # noqa: E402

from sceneit import media, video_index  # noqa: E402
from sceneit.evaluate import index_size_mb  # noqa: E402
from sceneit.film_durations import store_film_seconds  # noqa: E402
from sceneit.ingest import INDEXED_FILMS, film_duration, raw_film_path  # noqa: E402
from sceneit.video_fingerprint import dct_hash, is_flat, luma, to_hash_grid  # noqa: E402

INDEX_PATH = sm.SET_DIR / "video_index_a.db"
STRIDE_PX = 2


def window_width(height: int = media.VIDEO_HEIGHT) -> int:
    """Layout A's shape at the index's frame height, rounded down to even as today's is."""
    width = int(height * ss.REEL_SCREEN[0] / ss.REEL_HEIGHT)
    return width - width % 2


def window_starts(frame_width: int) -> list[int]:
    """Left edges, every STRIDE_PX, the last flush with the right edge."""
    last = frame_width - window_width()
    assert last >= 0, frame_width
    starts = list(range(0, last + 1, STRIDE_PX))
    return starts if starts[-1] == last else starts + [last]


def window_hashes(frame: np.ndarray) -> list[tuple[int, int]]:
    """[(window number from 1, hash)] of one RGB frame; flat windows are left out."""
    grey, out = luma(frame), []
    for number, left in enumerate(window_starts(grey.shape[1]), 1):
        grid = to_hash_grid(grey[:, left:left + window_width()])
        if not is_flat(grid):
            out.append((number, dct_hash(grid)))
    return out


def index_film(conn, film: str, path: Path) -> int:
    """Stream one film into the index; returns the hashes stored."""
    store_film_seconds(conn, film, film_duration(path))
    stored, batch = 0, []
    for number, frame in enumerate(media.video_frames(path)):
        batch += [(film, number, window, value) for window, value in window_hashes(frame)]
        if number % video_index.INSERT_BATCH_FRAMES == 0:
            sm.check_free_space()
            video_index._insert_rows(conn, batch)
            stored, batch = stored + len(batch), []
    video_index._insert_rows(conn, batch)
    return stored + len(batch)


def build(films: dict[str, Path], out: Path) -> int:
    """Build beside out and move it there at the end, so a stopped run leaves no index."""
    part = out.with_name(f".{out.name}.part")
    part.unlink(missing_ok=True)
    conn = video_index.open_video_db(part, create=True)
    total = 0
    for film, path in films.items():
        started = time.monotonic()
        stored = index_film(conn, film, path)
        total += stored
        print(f"  {film}: {stored} hashes, {time.monotonic() - started:.0f} s", file=sys.stderr,
              flush=True)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA journal_mode=DELETE")   # one file, so that it can be moved
    conn.close()
    part.replace(out)
    return total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build V4's scratch index.")
    parser.add_argument("--rebuild", action="store_true", help="replace an existing scratch index")
    args = parser.parse_args(argv)
    if INDEX_PATH.exists() and not args.rebuild:
        print(f"skipped: {INDEX_PATH} exists ({index_size_mb(INDEX_PATH):.1f} MB)")
        return 0
    try:
        sm.check_free_space()
        total = build({f: raw_film_path(f) for f in INDEXED_FILMS}, INDEX_PATH)
    except (OSError, RuntimeError, AssertionError, ValueError) as exc:
        return rp.print_error(str(exc), "Fix the cause, then run this again")
    print(f"index: {INDEX_PATH}\nfilms: {len(INDEXED_FILMS)}\nhashes: {total}\n"
          f"window: {window_width()}x{media.VIDEO_HEIGHT} every {STRIDE_PX} px\n"
          f"size_mb: {index_size_mb(INDEX_PATH):.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
