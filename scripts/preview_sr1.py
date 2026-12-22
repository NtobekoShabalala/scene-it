#!/usr/bin/env python3
"""One preview sheet per layout of the practice screen recordings (task SR-1).

Run from the project root, after scripts/make_sr1_recordings.py:

    .venv/bin/python scripts/preview_sr1.py

Writes reports/sr1_preview/<layout>.jpg with every clip of the layout. Each tile
shows the middle frame twice: the whole screen with the true box outlined in green
(and the picture inside a film's own border in yellow), and next to it the V1 crop,
which is what is inside the green box. For a person to look at before any query.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_multiscene as ms  # noqa: E402  (sibling scripts)
import preview_realworld_set as pr  # noqa: E402
import realworld_plan as rp  # noqa: E402
import sr1_manifest as sm  # noqa: E402

PREVIEW_DIR = Path("reports/sr1_preview")
TILE = (190, 400)        # each of the two pictures, width x height
COLUMNS = 9
WORKERS = 3
OUTLINE_PX = 4           # on the full-size frame, drawn inside the box
BOX_BGR = (0, 230, 0)
INNER_BGR = (0, 230, 255)
LABEL_LINES = 3


def cut(frame: np.ndarray, box: sm.Box) -> np.ndarray:
    return frame[box.y:box.y + box.h, box.x:box.x + box.w]


def outlined(frame: np.ndarray, box: sm.Box, colour: tuple[int, int, int]) -> np.ndarray:
    """A copy with the box's edge drawn just inside it."""
    out, half = frame.copy(), OUTLINE_PX // 2
    cv2.rectangle(out, (box.x + half, box.y + half),
                  (box.x + box.w - 1 - half, box.y + box.h - 1 - half), colour, OUTLINE_PX)
    return out


def fitted(picture: np.ndarray, size: tuple[int, int] = TILE) -> np.ndarray:
    """picture scaled into size with its shape kept, on the sheet's background."""
    width, height = size
    scale = min(width / picture.shape[1], height / picture.shape[0])
    shown = cv2.resize(picture, (max(1, round(picture.shape[1] * scale)),
                                 max(1, round(picture.shape[0] * scale))),
                       interpolation=cv2.INTER_AREA)
    out = np.full((height, width, pr.BGR), pr.BACKGROUND, np.uint8)
    top, left = (height - shown.shape[0]) // 2, (width - shown.shape[1]) // 2
    out[top:top + shown.shape[0], left:left + shown.shape[1]] = shown
    return out


def label_lines(r: sm.Recording) -> list[str]:
    known = "" if r.in_catalogue else " (outsider)"
    return [f"{r.segment}{known}", f"box {r.box_x},{r.box_y} {r.box_w}x{r.box_h}  {r.half}",
            f"above {r.above_px} px, below {r.below_px} px"]


def tile(r: sm.Recording) -> np.ndarray:
    frame = pr.middle_frame(Path(r.path), (r.screen_w, r.screen_h))
    screen = outlined(frame, r.box, BOX_BGR)
    if r.inner != r.box:
        screen = outlined(screen, r.inner, INNER_BGR)
    gap = np.full((TILE[1], pr.GAP_PX, pr.BGR), pr.BACKGROUND, np.uint8)
    pair = np.hstack([fitted(screen), gap, fitted(cut(frame, r.box))])
    return pr.labelled_tile(pair, label_lines(r))[:TILE[1] + LABEL_LINES * pr.LINE_PX + pr.GAP_PX]


def sheet(recordings: list[sm.Recording]) -> np.ndarray:
    with ThreadPoolExecutor(WORKERS) as pool:
        return pr.grid(list(pool.map(tile, recordings)), COLUMNS)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Preview sheets of the practice recordings.")
    parser.add_argument("--layouts", nargs="+", choices=sm.LAYOUTS, default=sm.LAYOUTS)
    parser.add_argument("--out", type=Path, default=PREVIEW_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        recordings = ms.read_rows(sm.MANIFEST_PATH, sm.Recording)
        args.out.mkdir(parents=True, exist_ok=True)
        rows = []
        for layout in args.layouts:
            some = [r for r in recordings if r.layout == layout]
            path = args.out / f"{layout}.jpg"
            assert cv2.imwrite(str(path), sheet(some), [cv2.IMWRITE_JPEG_QUALITY, pr.JPEG_QUALITY])
            rows.append(f"{layout},{len(some)},{path.as_posix()}")
    except (OSError, RuntimeError, AssertionError, ValueError, subprocess.SubprocessError) as exc:
        return rp.print_error(str(exc), "Run `.venv/bin/python scripts/make_sr1_recordings.py` first")
    print("\n".join(rp.table("sheets", "layout,clips,path", rows)
                    + ["help[1]:", "  Look at the sheets before any matching is run"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
