#!/usr/bin/env python3
"""Picture preview of the real-world clips: one middle frame per clip, labelled.

Run from the project root, after scripts/make_realworld_clips.py:

    .venv/bin/python scripts/preview_realworld_set.py

Writes reports/realworld_preview/<recipe>.jpg: the clips of one recipe in a
grid, each frame labelled with its film, start and the parameters from
`notes`. For a person to look at before --freeze. No matching: it only decodes
one frame of each clip (tests/test_preview_realworld_set.py asserts the ban).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import textwrap
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_realworld_set as ck  # noqa: E402  (sibling scripts)
import make_realworld_clips as mk  # noqa: E402
import realworld_plan as rp  # noqa: E402

from sceneit.ingest import film_duration  # noqa: E402

PREVIEW_DIR = Path("reports/realworld_preview")
# Tile (width, height) and columns per orientation: about 1100 px wide sheets.
TILE = {rp.PORTRAIT: (216, 384), rp.LANDSCAPE: (360, 240)}
COLUMNS = {rp.PORTRAIT: 5, rp.LANDSCAPE: 3}
LABEL_LINES = 8
LINE_PX = 14
LABEL_FONT = cv2.FONT_HERSHEY_SIMPLEX
LABEL_SCALE = 0.38
CHAR_PX = 7          # rough width of one label character at LABEL_SCALE
GAP_PX = 6
BACKGROUND = 32      # dark grey
TEXT_GREY = 230
JPEG_QUALITY = 90
BGR = 3


def label_lines(record: dict[str, str], width_px: int) -> list[str]:
    """Film, recipe and start, then the generator's parameters wrapped to the tile."""
    negative = "" if record["in_catalogue"] == "true" else " (negative)"
    head = [f"{record['film_id']}{negative}",
            f"{record['recipe']} start {float(record['true_start_seconds']):.1f}s "
            f"{record['content']} audio={record['audio']}"]
    generated = record["notes"].split(f"{mk.GENERATOR}: ")[-1]
    params = [p for p in generated.split(mk.PARAM_JOIN) if not p.startswith("seed=")]
    width = width_px // CHAR_PX
    lines = [part for line in head + [", ".join(params)]
             for part in textwrap.wrap(line, width=width)]
    if len(lines) > LABEL_LINES:
        lines = lines[:LABEL_LINES - 1] + [lines[LABEL_LINES - 1][:-3] + "..."]
    return lines


def labelled_tile(frame: np.ndarray, lines: list[str]) -> np.ndarray:
    """frame with a label strip below it."""
    height, width = frame.shape[:2]
    strip = np.full((LABEL_LINES * LINE_PX + GAP_PX, width, BGR), BACKGROUND, np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(strip, line, (GAP_PX // 2, (i + 1) * LINE_PX), LABEL_FONT, LABEL_SCALE,
                    (TEXT_GREY,) * BGR, 1, cv2.LINE_AA)
    return np.vstack([frame, strip])


def grid(tiles: list[np.ndarray], columns: int) -> np.ndarray:
    """Tiles of one shape in rows of `columns`, GAP_PX apart; empty cells stay background."""
    assert tiles and all(t.shape == tiles[0].shape for t in tiles), "tiles differ in shape"
    tile_h, tile_w = tiles[0].shape[:2]
    rows = -(-len(tiles) // columns)
    sheet = np.full((rows * (tile_h + GAP_PX) + GAP_PX, columns * (tile_w + GAP_PX) + GAP_PX, BGR),
                    BACKGROUND, np.uint8)
    for i, tile in enumerate(tiles):
        top = GAP_PX + (i // columns) * (tile_h + GAP_PX)
        left = GAP_PX + (i % columns) * (tile_w + GAP_PX)
        sheet[top:top + tile_h, left:left + tile_w] = tile
    return sheet


def middle_frame(path: Path, size: tuple[int, int]) -> np.ndarray:
    """The clip's middle frame, fitted into size (width, height) with black bars."""
    width, height = size
    fit = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{film_duration(path) / 2:.3f}",
         "-i", str(path), "-frames:v", "1", "-vf", fit, "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-"], capture_output=True)
    if result.returncode != 0 or len(result.stdout) != width * height * BGR:
        raise RuntimeError(f"no middle frame from {path.name}: {result.stderr.decode().strip()}")
    return np.frombuffer(result.stdout, np.uint8).reshape(height, width, BGR)


def recipe_sheet(records: list[dict[str, str]]) -> np.ndarray:
    orientation = records[0]["orientation"]
    size = TILE[orientation]
    tiles = []
    for record in records:
        print(f"  {Path(record['path']).name} ...", file=sys.stderr)
        tiles.append(labelled_tile(middle_frame(Path(record["path"]), size),
                                   label_lines(record, size[0])))
    return grid(tiles, COLUMNS[orientation])


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Picture preview of the real-world clips.")
    parser.add_argument("--manifest", type=Path, default=ck.MANIFEST_PATH)
    parser.add_argument("--out", type=Path, default=PREVIEW_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        with args.manifest.open(newline="") as fh:
            records = mk.parse_records(fh.read())
        args.out.mkdir(parents=True, exist_ok=True)
        lines = []
        for recipe in rp.RECIPES:
            chosen = [r for r in records if r["recipe"] == recipe]
            path = args.out / f"{recipe}.jpg"
            cv2.imwrite(str(path), recipe_sheet(chosen), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
            lines.append(f"{recipe},{len(chosen)},{path.as_posix()}")
    except (OSError, RuntimeError, AssertionError, ValueError) as exc:
        print(f"error: {exc}\nhelp[1]:\n  Run `.venv/bin/python scripts/make_realworld_clips.py` "
              "first")
        return 1
    print("\n".join([f"preview: {args.out}"] + rp.table("images", "recipe,clips,path", lines)
                    + [f"total: {sum(int(line.split(',')[1]) for line in lines)} clips",
                       "help[1]:", "  Look at the images, then run "
                       "`.venv/bin/python scripts/check_realworld_set.py --freeze`"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
