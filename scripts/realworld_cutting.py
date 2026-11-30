#!/usr/bin/env python3
"""Cutting list and manifest template for the real-world clip set. No matching.

Run from the project root:

    .venv/bin/python scripts/realworld_cutting.py             # the cutting list
    .venv/bin/python scripts/realworld_cutting.py --template  # the manifest to fill in

Both come from data/realworld/plan.csv. The cutting list
(data/realworld/cutting_list.csv, also printed) can be written again at any
time. --template writes data/realworld/manifest.csv once: it never replaces an
existing one, because the user edits it.

Which time to use: if the editor shows clock time, use start_clock and
end_clock (HH:MM:SS.mmm, independent of frame rate); otherwise use the
film-rate timecode (start_tc, end_tc). The seconds columns are the reference
either way.

Timecode rule. start_tc and end_tc are HH:MM:SS.ff: the frame nearest to the
planned second, at the file's avg_frame_rate, named in tc_rate.
- 29.97 fps is drop-frame, so it stays within 0.1 s of clock time (non-drop
  reads 1.4 s low near the end of the_immigrant). If the editor's viewer counts
  non-drop at 29.97, use the clock or the seconds.
- 23.976 fps is non-drop (drop-frame is not defined for it): it reads 0.1 %
  low, about 0.3 s at the_skeleton_dance's latest planned cut.
- felix_busts_a_bubble.mpg reports 29.97, but its stored frames are 23.976 fps
  film with pulldown flags. HH:MM:SS is clock time whichever rate the editor
  picks; only .ff is ambiguous.

The set is sealed: this script must never import anything that queries
(tests/test_realworld_cutting.py asserts it).
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from dataclasses import astuple, dataclass, fields
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_realworld_set as ck  # noqa: E402  (sibling scripts)
import realworld_plan as rp  # noqa: E402
from build_clips import DEFAULT_LICENCE  # noqa: E402

from sceneit.ingest import raw_film_path  # noqa: E402

CUTTING_LIST_PATH = rp.REALWORLD_DIR / "cutting_list.csv"

# One short line per recipe, from docs/real_world_set.md.
EDITS = {
    "R1": "portrait 9:16 crop with a slow pan (keyframed)",
    "R2": "portrait 9:16 crop, static or panned",
    "R3": "portrait 9:16 crop, light filter allowed",
    "R4": "portrait 9:16 frame, whole picture scaled to fit, blurred copy behind",
    "R5": "landscape, strong grade or filter",
    "R6": "landscape",
    "R7": "landscape, captions, a sticker or watermark, mild grade",
    "R8": "portrait 9:16 crop, short",
}
AUDIO_STEPS = {
    rp.ORIGINAL: "keep audio",
    rp.MUTED: "mute audio",
    rp.REPLACED: "replace audio with music (not a dev/test resound track)",
    rp.NO_AUDIO: "film has no audio: leave silent",
}
PICK = "pick: title card, held-still, dark or plain, inside a free span (see --spans)"

MS_PER_SECOND = 1000
SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60

# Drop-frame timecode (SMPTE): at 29.97 fps the labels of the first 2 frames of
# every minute are skipped, except every tenth minute. No frame is lost; only
# numbers are, so the label keeps up with the clock.
DROP_RATE = Fraction(30000, 1001)
DROP_NOMINAL_FPS = 30
DROPPED_LABELS = 2
DROP_MINUTES = 10
DROP_FRAMES_PER_MINUTE = DROP_NOMINAL_FPS * SECONDS_PER_MINUTE - DROPPED_LABELS
DROP_FRAMES_PER_BLOCK = DROP_MINUTES * DROP_FRAMES_PER_MINUTE + DROPPED_LABELS


@dataclass(frozen=True)
class CutRow:
    """One clip of the cutting list, in cutting_list.csv column order."""

    file: str
    start_clock: str
    end_clock: str
    film_file: str
    recipe: str
    what_to_do: str
    start_tc: str
    end_tc: str
    tc_rate: str
    start_s: str
    end_s: str
    target_length_s: str
    speed: str


CUT_COLUMNS = tuple(f.name for f in fields(CutRow))


# ---------------------------------------------------------------------------
# Times
# ---------------------------------------------------------------------------


def _hms(seconds: int) -> str:
    minutes, second = divmod(seconds, SECONDS_PER_MINUTE)
    hour, minute = divmod(minutes, MINUTES_PER_HOUR)
    return f"{hour:02d}:{minute:02d}:{second:02d}"


def clock(seconds: float) -> str:
    """Real time as HH:MM:SS.mmm, whatever the frame rate."""
    assert seconds >= 0, f"negative time {seconds}"
    whole, ms = divmod(round(seconds * MS_PER_SECOND), MS_PER_SECOND)
    return f"{_hms(whole)}.{ms:03d}"


def _drop_frame_label(frame: int) -> int:
    """The frame number a drop-frame timecode shows for a frame count."""
    blocks, rest = divmod(frame, DROP_FRAMES_PER_BLOCK)
    drops = max(0, (rest - DROPPED_LABELS) // DROP_FRAMES_PER_MINUTE)
    return frame + DROPPED_LABELS * ((DROP_MINUTES - 1) * blocks + drops)


def timecode(seconds: float, fps: Fraction) -> str:
    """HH:MM:SS.ff of the frame nearest to seconds; drop-frame at 29.97 fps."""
    assert seconds >= 0, f"negative time {seconds}"
    frame = round(seconds * fps)
    if fps == DROP_RATE:
        frame = _drop_frame_label(frame)
    whole, part = divmod(frame, round(fps))
    return f"{_hms(whole)}.{part:02d}"


def rate_name(fps: Fraction) -> str:
    """The rate and counting rule, e.g. '29.97 drop-frame'."""
    number = f"{round(float(fps), 3):g}" if fps != DROP_RATE else "29.97"
    if fps == DROP_RATE:
        return f"{number} drop-frame"
    return number if fps.denominator == 1 else f"{number} non-drop"


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


def clip_name(row: rp.PlanRow) -> str:
    name = f"{row.film_id}_{row.recipe}.mp4"
    assert ck.SAFE_NAME.fullmatch(name), name
    return name


def template_row(row: rp.PlanRow) -> dict[str, str]:
    """The manifest row of one planned clip; content and notes left to the user."""
    start = row.true_start_seconds
    return {
        "path": (ck.CLIPS_DIR / clip_name(row)).as_posix(),
        "film_id": row.film_id,
        "true_start_seconds": "" if start is None else str(start),
        "distortion_type": row.recipe,
        "in_catalogue": str(row.in_catalogue).lower(),
        "split": ck.SPLIT,
        "licence": DEFAULT_LICENCE,
        "recipe": row.recipe,
        "speed": str(row.speed),
        "orientation": row.orientation,
        "audio": row.audio,
        "content": "",
        "notes": "",
    }


def what_to_do(row: rp.PlanRow) -> str:
    """The edit in one short line."""
    parts = [EDITS[row.recipe]]
    if row.recipe == rp.SPEED_RECIPE:
        parts.append(f"change speed to {row.speed:g}x")
    parts.append(AUDIO_STEPS[row.audio])
    if row.recipe == rp.SPEED_RECIPE and row.audio == rp.ORIGINAL:
        parts.append("write in notes if pitch was kept")
    line = ", ".join(parts)
    return f"{line}; {PICK}" if row.true_start_seconds is None else line


def cutting_row(row: rp.PlanRow, film_file: str, fps: Fraction) -> CutRow:
    """One line of the cutting list. Start and end are times in the film."""
    start = row.true_start_seconds
    times = ("",) * 6
    if start is not None:
        end = start + row.source_span_s
        times = (clock(start), clock(end), timecode(start, fps), timecode(end, fps),
                 f"{start:.3f}", f"{end:.3f}")
    return CutRow(clip_name(row), times[0], times[1], film_file, row.recipe, what_to_do(row),
                  times[2], times[3], rate_name(fps), times[4], times[5],
                  f"{row.target_length_s:g}", f"{row.speed:g}")


def cutting_rows(plan: list[rp.PlanRow]) -> list[CutRow]:
    """The whole list, in plan order; film names and rates read from data/raw/."""
    paths = {film: raw_film_path(film) for film in {r.film_id for r in plan}}
    rates = {film: ck.frame_rate(path) for film, path in paths.items()}
    return [cutting_row(r, paths[r.film_id].name, rates[r.film_id]) for r in plan]


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def csv_lines(rows: list[CutRow]) -> list[str]:
    """Rows as CSV text: the file and the printed table use the same lines."""
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(astuple(row) for row in rows)
    return buffer.getvalue().splitlines()


def write_cutting_list(plan: list[rp.PlanRow], path: Path) -> int:
    rows = cutting_rows(plan)
    lines = csv_lines(rows)
    path.write_text("\n".join([",".join(CUT_COLUMNS)] + lines) + "\n")
    out = [f"cutting_list: {path}"] + rp.table("cuts", ",".join(CUT_COLUMNS), lines)
    out += [f"total: {len(rows)} clips ({sum(not r.start_s for r in rows)} to pick by hand)",
            "help[2]:",
            "  Run `.venv/bin/python scripts/realworld_plan.py --spans` for the free spans",
            "  Run `.venv/bin/python scripts/realworld_cutting.py --template` for the manifest"]
    print("\n".join(out))
    return 0


def write_template(plan: list[rp.PlanRow], path: Path, clips_dir: Path) -> int:
    if path.exists():
        return rp.print_error(f"{path} already exists and may hold your edits",
                              f"Move {path} away yourself if you really want a new template")
    rows = [template_row(row) for row in plan]
    clips_dir.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=ck.REALWORLD_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    blank = sum(not r["true_start_seconds"] for r in rows)
    print(f"manifest: {path}\nrows: {len(rows)}\n"
          f"to_fill: content on {len(rows)} rows, true_start_seconds on {blank} (R2 and R8)\n"
          "help[2]:\n  Correct true_start_seconds on every row cut elsewhere than planned\n"
          "  Run `.venv/bin/python scripts/check_realworld_set.py` to see what is left")
    return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cutting list for the real-world clip set.")
    parser.add_argument("--template", action="store_true",
                        help="write the manifest to fill in, instead of the cutting list")
    parser.add_argument("--plan", type=Path, default=rp.PLAN_PATH)
    parser.add_argument("--manifest", type=Path, default=ck.MANIFEST_PATH)
    parser.add_argument("--clips", type=Path, default=ck.CLIPS_DIR)
    parser.add_argument("--out", type=Path, default=CUTTING_LIST_PATH)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        plan = rp.load_plan(args.plan)
        if args.template:
            return write_template(plan, args.manifest, args.clips)
        return write_cutting_list(plan, args.out)
    except (OSError, RuntimeError, ValueError, AssertionError) as exc:
        return rp.print_error(str(exc), "Check data/raw/, and run "
                              "`.venv/bin/python scripts/realworld_plan.py` if there is no plan")


if __name__ == "__main__":
    sys.exit(main())
