#!/usr/bin/env python3
"""Technical checks on the finished real-world clips. No matching.

Run from the project root:

    .venv/bin/python scripts/check_realworld_set.py            # check
    .venv/bin/python scripts/check_realworld_set.py --freeze   # check, then write checksums

Reads data/realworld/manifest.csv, data/realworld/plan.csv and the clips in
data/realworld/clips/, and checks them against docs/real_world_set.md with
ffprobe only. --freeze writes docs/realworld_checksums.txt, and only if every
check passes. The set is sealed: this script must never import anything that
queries (tests/test_check_realworld_set.py asserts it).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import math
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import realworld_plan as rp  # noqa: E402  (sibling script)

from sceneit import media  # noqa: E402
from sceneit.ingest import film_duration, raw_film_path  # noqa: E402
from sceneit.manifest import MANIFEST_COLUMNS  # noqa: E402

MANIFEST_PATH = rp.REALWORLD_DIR / "manifest.csv"
CLIPS_DIR = rp.REALWORLD_DIR / "clips"
CHECKSUMS_PATH = Path("docs/realworld_checksums.txt")

# The project's manifest columns, then the spec's extra ones.
EXTRA_COLUMNS = ("recipe", "speed", "orientation", "audio", "content", "notes")
REALWORLD_COLUMNS = MANIFEST_COLUMNS + EXTRA_COLUMNS
SPLIT = "realworld"

TITLE_CARD = "title_card"
HARD_CONTENT = (TITLE_CARD, "held_still", "dark", "plain")
CONTENT = HARD_CONTENT + ("normal",)

# How far an editor's start may be from the plan's (user, 2026-11-30).
PLAN_START_TOLERANCE_S = 1.0
# Exports end on a whole frame and AAC pads the end: up to a few hundredths.
DURATION_TOLERANCE_S = 0.1
# "About 10 s of source" for R6: accepted distance from 10 s.
SPEED_SOURCE_TOLERANCE_S = 2.0
SPEED_TOLERANCE = 1e-6
# 29.97 fps passes as 30.
FPS_TOLERANCE = 0.05
# Editors round odd sizes to even ones.
SIZE_TOLERANCE_PX = 2
# Below one 16-bit step (1/32768 = -90.3 dBFS): nothing but digital silence.
SILENCE_DBFS = -90.0
DECODE_FRAMES = 5
HASH_BLOCK_BYTES = 1 << 20
# ffprobe's filter syntax gives other characters (: , ' [ space) a meaning.
SAFE_NAME = re.compile(r"[A-Za-z0-9_.+-]+")


@dataclass(frozen=True)
class Row:
    """One clip as listed in data/realworld/manifest.csv."""

    path: Path
    film_id: str
    true_start_s: float | None  # None: not filled in yet
    distortion_type: str
    in_catalogue: bool
    split: str
    recipe: str
    speed: float
    orientation: str
    audio: str
    content: str

    @property
    def name(self) -> str:
        return self.path.name


@dataclass(frozen=True)
class ClipInfo:
    """What ffprobe says about one clip."""

    duration_s: float
    size: tuple[int, int]
    fps: float
    frames_decoded: int
    peak_dbfs: float | None  # None: no audio stream; -inf: digital silence

    def source_end_s(self, row: Row) -> float:
        assert row.true_start_s is not None, f"{row.name}: no start"
        return row.true_start_s + self.duration_s * row.speed


@dataclass(frozen=True)
class SourceInfo:
    """What the checks need to know about one source film."""

    has_audio: bool
    sizes: tuple[tuple[int, int], ...]  # stored and display size
    spans: list[rp.Span]                # free spans after the opening
    title_spans: list[rp.Span]          # free spans with the opening allowed


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def load_realworld_manifest(path: Path) -> list[Row]:
    """Every row of the real-world manifest; refuses any other header."""
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == REALWORLD_COLUMNS, (
            f"manifest columns {reader.fieldnames} != {list(REALWORLD_COLUMNS)}")
        return [_row(record) for record in reader]


def _row(record: dict[str, str]) -> Row:
    name = record["path"]
    assert record["in_catalogue"] in ("true", "false"), f"{name}: in_catalogue not true/false"
    try:
        start = float(record["true_start_seconds"]) if record["true_start_seconds"] else None
        speed = float(record["speed"])
    except ValueError:
        raise ValueError(f"{name}: true_start_seconds and speed must be numbers") from None
    assert start is None or (math.isfinite(start) and start >= 0), (
        f"{name}: bad true_start_seconds {start}")
    assert math.isfinite(speed) and speed > 0, f"{name}: bad speed {speed}"
    return Row(Path(name), record["film_id"], start, record["distortion_type"],
               record["in_catalogue"] == "true", record["split"], record["recipe"], speed,
               record["orientation"], record["audio"], record["content"])


def _ffprobe(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(["ffprobe", "-v", "error", *args], capture_output=True,
                            text=True, cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    return result.stdout


def peak_dbfs(path: Path) -> float:
    """Highest sample level of the clip's audio, in dBFS (-inf: all zero)."""
    graph = f"amovie={path.name},astats=metadata=1"
    out = _ffprobe(["-f", "lavfi", "-i", graph, "-show_entries",
                    "frame_tags=lavfi.astats.Overall.Peak_level", "-of", "csv=p=0"],
                   cwd=path.parent)
    levels = [float(line.strip(",")) for line in out.split() if line.strip(",")]
    return max(levels, default=-math.inf)


def frame_rate(path: Path) -> Fraction:
    """Average frame rate of the first video stream (0 when ffprobe has none)."""
    rate = _ffprobe(["-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                     "-of", "default=nw=1:nk=1", str(path)]).split()
    if not rate:
        raise RuntimeError(f"no video stream in {path}")
    return Fraction(0) if rate[0].endswith("/0") else Fraction(rate[0])


def probe_clip(path: Path) -> ClipInfo:
    """Raises RuntimeError when ffprobe cannot read the clip."""
    frames = _ffprobe(["-select_streams", "v:0", "-read_intervals", f"%+#{DECODE_FRAMES}",
                       "-show_entries", "frame=media_type", "-of", "csv=p=0", str(path)])
    return ClipInfo(film_duration(path), media.video_size(path), float(frame_rate(path)),
                    frames.count("video"),
                    peak_dbfs(path) if media.has_audio(path) else None)


def source_sizes(path: Path) -> tuple[tuple[int, int], ...]:
    """Stored size, and the size shown on screen when pixels are not square."""
    width, height = media.video_size(path)
    out = _ffprobe(["-select_streams", "v:0", "-show_entries", "stream=sample_aspect_ratio",
                    "-of", "default=nw=1:nk=1", str(path)]).split()
    match = re.fullmatch(r"(\d+):(\d+)", out[0]) if out else None
    if not match or "0" in match.groups():
        return ((width, height),)
    shown = round(width * int(match[1]) / int(match[2]))
    return tuple(dict.fromkeys(((width, height), (shown, height))))


def probe_source(film: str, starts: dict[str, list[float]]) -> SourceInfo:
    path = raw_film_path(film)
    duration = film_duration(path)
    return SourceInfo(media.has_audio(path), source_sizes(path),
                      rp.film_free_spans(film, starts, duration),
                      rp.film_free_spans(film, starts, duration, opening_s=0.0))


# ---------------------------------------------------------------------------
# Checks on the manifest alone
# ---------------------------------------------------------------------------


def row_errors(row: Row, source_has_audio: bool) -> list[str]:
    """Fields that do not fit the recipe. The film and recipe must be known."""
    recipe = rp.RECIPES[row.recipe]
    wanted = {
        "distortion_type": (row.distortion_type, row.recipe),
        "split": (row.split, SPLIT),
        "in_catalogue": (row.in_catalogue, row.film_id in rp.INDEXED_FILMS),
        "orientation": (row.orientation, recipe.orientation),
        "audio": (row.audio, rp.planned_audio(row.recipe, source_has_audio)),
    }
    errors = [f"{row.name}: {field} is {got!r}, expected {want!r}"
              for field, (got, want) in wanted.items() if got != want]
    speeds = rp.SPEEDS if row.recipe == rp.SPEED_RECIPE else (rp.NORMAL_SPEED,)
    if not any(abs(row.speed - s) <= SPEED_TOLERANCE for s in speeds):
        errors.append(f"{row.name}: speed {row.speed:g} not in {speeds}")
    return errors + start_errors(row) + content_errors(row)


def start_errors(row: Row) -> list[str]:
    if row.true_start_s is not None:
        return []
    return [f"{row.name}: true_start_seconds is blank; fill in the film time, in seconds, "
            "of the clip's first frame"]


def content_errors(row: Row) -> list[str]:
    """Every row needs a content tag; hand-picked recipes need hard content."""
    allowed = HARD_CONTENT if rp.RECIPES[row.recipe].by_hand else CONTENT
    if row.content in allowed:
        return []
    if not row.content:
        return [f"{row.name}: content is blank; fill in one of {', '.join(allowed)}"]
    return [f"{row.name}: content is {row.content!r}; {row.recipe} must be one of "
            f"{', '.join(allowed)}"]


def count_errors(rows: list[Row]) -> list[str]:
    """72 rows, one per film (or negative group) and recipe, no path twice."""
    errors = []
    if len(rows) != rp.CLIP_COUNT:
        errors.append(f"{len(rows)} rows, expected {rp.CLIP_COUNT}")
    counts = Counter((rp.GROUP_OF[r.film_id], r.recipe) for r in rows)
    for group in rp.GROUPS:
        for recipe in rp.RECIPES:
            if counts[(group, recipe)] != 1:
                errors.append(f"{group} {recipe}: {counts[(group, recipe)]} clips, expected 1")
    for path, n in sorted(Counter(r.path for r in rows).items()):
        if n > 1:
            errors.append(f"{path}: listed {n} times")
    return errors


def unknown_errors(rows: list[Row]) -> list[str]:
    errors = []
    for row in rows:
        if row.film_id not in rp.GROUP_OF:
            errors.append(f"{row.name}: unknown film_id {row.film_id!r}")
        if row.recipe not in rp.RECIPES:
            errors.append(f"{row.name}: unknown recipe {row.recipe!r}")
    return errors


def plan_errors(rows: list[Row], plan: list[rp.PlanRow]) -> list[str]:
    """Rows that depart from plan.csv.

    Rows are paired by film group and recipe. The file and speed must match on
    every row (the episode is seeded for hand-picked recipes too); the start
    only where the plan has one.
    """
    planned = {(rp.GROUP_OF[p.film_id], p.recipe): p for p in plan}
    errors = []
    for key in planned.keys() - {(rp.GROUP_OF[r.film_id], r.recipe) for r in rows}:
        errors.append(f"{key[0]} {key[1]}: in the plan, not in the manifest")
    for row in rows:
        want = planned.get((rp.GROUP_OF[row.film_id], row.recipe))
        if want is None:
            errors.append(f"{row.name}: {row.film_id} {row.recipe} is not in the plan")
            continue
        if row.film_id != want.film_id:
            errors.append(f"{row.name}: film_id {row.film_id}, plan has {want.film_id}")
        if abs(row.speed - want.speed) > SPEED_TOLERANCE:
            errors.append(f"{row.name}: speed {row.speed:g}, plan has {want.speed:g}")
        start = want.true_start_seconds
        limit = PLAN_START_TOLERANCE_S + rp.FLOAT_SLACK_S
        if None not in (start, row.true_start_s) and abs(row.true_start_s - start) > limit:
            errors.append(f"{row.name}: starts at {row.true_start_s:.3f} s, plan has {start:.3f} s")
    return sorted(errors)


# ---------------------------------------------------------------------------
# Checks on the clips
# ---------------------------------------------------------------------------


def _within(value: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] - DURATION_TOLERANCE_S <= value <= bounds[1] + DURATION_TOLERANCE_S


def duration_errors(row: Row, info: ClipInfo) -> list[str]:
    recipe = rp.RECIPES[row.recipe]
    if row.recipe == rp.SPEED_RECIPE:
        source_s = info.duration_s * row.speed
        if abs(source_s - rp.SPEED_SOURCE_S) > SPEED_SOURCE_TOLERANCE_S:
            return [f"{row.name}: {source_s:.2f} s of source, expected about "
                    f"{rp.SPEED_SOURCE_S:g} s"]
        bounds = (0.0, rp.LONG_LENGTH_S[1])
    elif recipe.may_be_long:
        bounds = (recipe.length_s[0], rp.LONG_LENGTH_S[1])
    else:
        bounds = recipe.length_s
    if _within(info.duration_s, bounds):
        return []
    return [f"{row.name}: lasts {info.duration_s:.2f} s, expected {bounds[0]:g}-{bounds[1]:g} s"]


def allowed_sizes(orientation: str, sources: tuple[tuple[int, int], ...]) -> list[tuple[int, int]]:
    """Export size; for landscape also the source's size when that is smaller."""
    export = rp.EXPORT_SIZES[orientation]
    if orientation == rp.PORTRAIT:
        return [export]
    return [export] + [s for s in sources if s[0] <= export[0] and s[1] <= export[1]]


def picture_errors(row: Row, info: ClipInfo, source: SourceInfo) -> list[str]:
    errors = []
    if info.frames_decoded < DECODE_FRAMES:
        errors.append(f"{row.name}: decoded {info.frames_decoded} of {DECODE_FRAMES} frames")
    width, height = info.size
    if (rp.PORTRAIT if height > width else rp.LANDSCAPE) != row.orientation:
        errors.append(f"{row.name}: {width}x{height} is not {row.orientation}")
    else:
        sizes = allowed_sizes(row.orientation, source.sizes)
        if not any(abs(width - w) <= SIZE_TOLERANCE_PX and abs(height - h) <= SIZE_TOLERANCE_PX
                   for w, h in sizes):
            text = " or ".join(f"{w}x{h}" for w, h in sizes)
            errors.append(f"{row.name}: {width}x{height}, expected {text}")
    if abs(info.fps - rp.EXPORT_FPS) > FPS_TOLERANCE:
        errors.append(f"{row.name}: {info.fps:.3f} fps, expected {rp.EXPORT_FPS}")
    return errors


def audio_errors(row: Row, info: ClipInfo) -> list[str]:
    """Muted and none: no stream or digital silence. Others: sound."""
    audible = info.peak_dbfs is not None and info.peak_dbfs >= SILENCE_DBFS
    wants_sound = row.audio in (rp.ORIGINAL, rp.REPLACED)
    if audible and not wants_sound:
        return [f"{row.name}: audio={row.audio} but the clip has sound "
                f"(peak {info.peak_dbfs:.1f} dBFS)"]
    if wants_sound and not audible:
        return [f"{row.name}: audio={row.audio} but the clip has no sound"]
    return []


def source_span_errors(row: Row, info: ClipInfo, source: SourceInfo) -> list[str]:
    """Positive clips must lie in a free span; title cards may use the opening."""
    if row.film_id not in rp.INDEXED_FILMS or row.true_start_s is None:
        return []
    spans = source.title_spans if row.content == TITLE_CARD else source.spans
    end = info.source_end_s(row)
    if rp.inside_a_span(spans, row.true_start_s, end):
        return []
    return [f"{row.name}: source span {row.true_start_s:.2f}-{end:.2f} s is not in a free span"]


def overlap_errors(rows: list[Row], infos: dict[Path, ClipInfo]) -> list[str]:
    """Clips of one film (negatives included) that share source time."""
    errors = []
    placed = [r for r in rows if r.path in infos and r.true_start_s is not None]
    for film in sorted({r.film_id for r in placed}):
        spans = sorted((r.true_start_s, infos[r.path].source_end_s(r), r.name)
                       for r in placed if r.film_id == film)
        last = None
        for span in spans:
            if last and span[0] < last[1] - rp.FLOAT_SLACK_S:
                errors.append(f"{span[2]}: overlaps {last[2]} in {film} "
                              f"({span[0]:.2f} s < {last[1]:.2f} s)")
            if last is None or span[1] > last[1]:
                last = span
    return errors


def long_clip_errors(infos: dict[Path, ClipInfo]) -> list[str]:
    n = count_long(infos)
    if n >= rp.N_LONG_ROWS:
        return []
    return [f"{n} clips of 20-30 s, expected at least {rp.N_LONG_ROWS}"]


def count_long(infos: dict[Path, ClipInfo]) -> int:
    return sum(_within(i.duration_s, rp.LONG_LENGTH_S) for i in infos.values())


def unlisted_errors(rows: list[Row], clips_dir: Path) -> list[str]:
    """Files in the clips folder that the manifest does not list."""
    listed = {r.path.resolve() for r in rows}
    found = sorted(p for p in clips_dir.iterdir() if not p.name.startswith(".")) \
        if clips_dir.exists() else []
    return [f"{p.name}: in {clips_dir} but not in the manifest"
            for p in found if p.resolve() not in listed]


def probe_all(rows: list[Row], clips_dir: Path) -> tuple[dict[Path, ClipInfo], list[str]]:
    """(ffprobe facts by path, errors for clips that cannot be read)."""
    infos, errors = {}, []
    for row in rows:
        if row.path.resolve().parent != clips_dir.resolve():
            errors.append(f"{row.path}: not in {clips_dir}")
        elif not SAFE_NAME.fullmatch(row.name):
            errors.append(f"{row.name}: use only letters, digits and _ . + - in the name")
        elif not row.path.is_file():
            errors.append(f"{row.path}: file not found")
        else:
            print(f"  probing {row.name} ...", file=sys.stderr)
            try:
                infos[row.path] = probe_clip(row.path)
            except (RuntimeError, ValueError, AssertionError) as exc:
                errors.append(f"{row.name}: cannot be read ({exc})")
    return infos, errors


def check_all(rows: list[Row], plan: list[rp.PlanRow], sources: dict[str, SourceInfo],
              clips_dir: Path) -> tuple[dict[Path, ClipInfo], list[str]]:
    """Every check. Rows with an unknown film or recipe stop the rest."""
    errors = unknown_errors(rows)
    if errors:
        return {}, errors
    errors = count_errors(rows) + plan_errors(rows, plan) + unlisted_errors(rows, clips_dir)
    infos, unreadable = probe_all(rows, clips_dir)
    errors += unreadable
    for row in rows:
        source, info = sources[row.film_id], infos.get(row.path)
        errors += row_errors(row, source.has_audio)
        if info is not None:
            errors += (duration_errors(row, info) + picture_errors(row, info, source)
                       + audio_errors(row, info) + source_span_errors(row, info, source))
    return infos, errors + overlap_errors(rows, infos) + long_clip_errors(infos)


# ---------------------------------------------------------------------------
# Freezing and output
# ---------------------------------------------------------------------------


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(HASH_BLOCK_BYTES):
            digest.update(block)
    return digest.hexdigest()


def checksum_lines(paths: list[Path]) -> list[str]:
    """'sha256  path', sorted by path (the format `shasum -a 256 -c` reads)."""
    return [f"{sha256_of(p)}  {p.as_posix()}" for p in sorted(paths, key=lambda p: p.as_posix())]


def summary_lines(rows: list[Row], infos: dict[Path, ClipInfo]) -> list[str]:
    per_group = []
    for group in rp.GROUPS:
        recipes = sorted(r.recipe for r in rows if rp.GROUP_OF.get(r.film_id) == group)
        per_group.append(f"{group},{len(recipes)},{' '.join(recipes) or '-'}")
    content = Counter(r.content for r in rows)
    return ([f"rows: {len(rows)} (expected {rp.CLIP_COUNT})",
             f"clips_read: {len(infos)}", f"long_clips: {count_long(infos)}"]
            + rp.table("counts", "group,n,recipes", per_group)
            + rp.table("content", "category,n", [f"{c},{content[c]}" for c in CONTENT]))


def _print_errors(errors: list[str], fix: str) -> int:
    for error in errors:
        print(f"error: {error}")
    print(f"errors: {len(errors)}\nhelp[1]:\n  {fix}")
    return 1


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check the finished real-world clips.")
    parser.add_argument("--freeze", action="store_true",
                        help="write the checksums if every check passes")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--plan", type=Path, default=rp.PLAN_PATH)
    parser.add_argument("--clips", type=Path, default=CLIPS_DIR)
    parser.add_argument("--checksums", type=Path, default=CHECKSUMS_PATH)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.freeze and args.checksums.exists():
        return _print_errors([f"{args.checksums} exists: the set is already frozen"],
                             "Frozen clips are never re-cut; drop a broken clip and report it")
    try:
        plan = rp.load_plan(args.plan)
        rows = load_realworld_manifest(args.manifest)
        starts = rp.segment_starts_by_film()
        films = sorted({r.film_id for r in rows} & rp.GROUP_OF.keys())
        sources = {film: probe_source(film, starts) for film in films}
    except (OSError, ValueError, AssertionError, RuntimeError) as exc:
        return _print_errors([str(exc)], "Run `.venv/bin/python scripts/realworld_plan.py`, cut "
                             "the clips, then fill in data/realworld/manifest.csv")
    infos, errors = check_all(rows, plan, sources, args.clips)
    print("\n".join(summary_lines(rows, infos)))
    if errors:
        return _print_errors(errors, "Fix the clips or the manifest, then run this check again")
    print("checks: all passed")
    if args.freeze:
        lines = checksum_lines([r.path for r in rows] + [args.plan, args.manifest])
        args.checksums.write_text("\n".join(lines) + "\n")
        print(f"checksums: {args.checksums} ({len(lines)} files)")
    print("help[1]:\n  Run `.venv/bin/python scripts/check_realworld_set.py --freeze` "
          "to freeze the set (once)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
