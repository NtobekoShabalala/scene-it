#!/usr/bin/env python3
"""Plan the cuts of the real-world clip set (docs/real_world_set.md). No matching.

Run from the project root:

    .venv/bin/python scripts/realworld_plan.py            # write the plan
    .venv/bin/python scripts/realworld_plan.py --spans    # list the free spans only

Writes data/realworld/plan.csv: one row per clip (72), with a seeded start
inside a free span of the source film for every recipe except R2 and R8, whose
footage the user picks by hand. An existing plan is kept unless --rebuild is
given. The set is sealed: this script must never import anything that queries
(tests/test_realworld_plan.py asserts it).
"""
from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import astuple, dataclass, fields
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_clips import story_end  # noqa: E402  (sibling script)

from sceneit import media  # noqa: E402
from sceneit.config import DEFAULT_SEED  # noqa: E402
from sceneit.seeding import clip_rng  # noqa: E402
from sceneit.ingest import (  # noqa: E402
    CLIP_DURATION_SECONDS,
    INDEXED_FILMS,
    MARGIN_SECONDS,
    START_DECIMALS,
    film_duration,
    raw_film_path,
)
from sceneit.manifest import MANIFEST_PATH, load_manifest  # noqa: E402

REALWORLD_DIR = Path("data/realworld")
PLAN_PATH = REALWORLD_DIR / "plan.csv"

# Negative films of this set, grouped: a group gets one clip per recipe, spread
# over its files. Never indexed and never queried, so deliberately not in
# ingest.CATALOGUE.
NEGATIVE_GROUPS = {
    "felix_cat": ("felix_cat_two_lip_time", "felix_cat_lends_a_hand", "felix_cat_in_the_swim"),
    "nosferatu": ("nosferatu",),
}
MIN_CLIPS_PER_EPISODE = 2

# Group name -> its source files. A positive film is a group of one.
GROUPS = {film: (film,) for film in INDEXED_FILMS} | NEGATIVE_GROUPS
GROUP_OF = {film: group for group, films in GROUPS.items() for film in films}

# Least distance between a clip's source span and any dev or test segment.
SEGMENT_MARGIN_S = 10.0
# Spec exception (2026-11-30, before any cutting): at 10 s only the last 20 s of
# this film would be free. Results for it are reported with the exception noted.
FILM_MARGIN_S = {"the_skeleton_dance": 4.0}

# Where this set's clips must end: the last clean frame before "The End", a
# closing title card or a fade to black. Read off frames sampled every 4 s on
# 2026-11-30, before any cutting. Kept apart from build_clips.story_end on
# purpose: changing that for a catalogue film would move its existing segments.
REALWORLD_END_S = {
    "felix_busts_a_bubble": 480.0,
    "one_week": 1332.0,
    "the_immigrant": 1436.0,
    "the_skeleton_dance": 322.0,
    "felix_cat_two_lip_time": 488.0,
    "felix_cat_lends_a_hand": 498.0,
    "felix_cat_in_the_swim": 380.0,
    "nosferatu": 4743.0,
}

PORTRAIT, LANDSCAPE = "portrait", "landscape"
ORIGINAL, MUTED, REPLACED, NO_AUDIO = "original", "muted", "replaced", "none"
NORMAL_SPEED = 1.0

# Clip lengths in seconds, from the spec.
USUAL_LENGTH_S = (8.0, 20.0)
LONG_LENGTH_S = (20.0, 30.0)
SHORT_LENGTH_S = (3.0, 5.0)


@dataclass(frozen=True)
class Recipe:
    """One edit recipe of docs/real_world_set.md."""

    orientation: str
    audio: str
    length_s: tuple[float, float] = USUAL_LENGTH_S
    by_hand: bool = False   # the user picks the footage: no seeded start
    may_be_long: bool = False


SPEED_RECIPE = "R6"
RECIPES = {
    "R1": Recipe(PORTRAIT, ORIGINAL, may_be_long=True),
    "R2": Recipe(PORTRAIT, MUTED, by_hand=True),
    "R3": Recipe(PORTRAIT, REPLACED, may_be_long=True),
    "R4": Recipe(PORTRAIT, ORIGINAL, may_be_long=True),
    "R5": Recipe(LANDSCAPE, REPLACED, may_be_long=True),
    SPEED_RECIPE: Recipe(LANDSCAPE, ORIGINAL),  # length follows from the speed
    "R7": Recipe(LANDSCAPE, ORIGINAL, may_be_long=True),
    "R8": Recipe(PORTRAIT, MUTED, length_s=SHORT_LENGTH_S, by_hand=True),
}
SPEEDS = (0.8, 0.9, 1.1, 1.5)
SPEED_SOURCE_S = 10.0  # R6 is "about 10 s of source"
N_LONG_ROWS = 4
CLIP_COUNT = len(GROUPS) * len(RECIPES)

# Seeded spans stay this far inside a free span (and so from each other).
# Why: a start set by hand in an editor is accurate to about 0.5 s.
PLACEMENT_PAD_S = 0.5
LENGTH_STEP_S = 0.1  # target lengths are whole tenths, easy to set in an editor
FLOAT_SLACK_S = 1e-6

# Export settings from the spec, printed so the editor is set once.
EXPORT_SIZES = {PORTRAIT: (1080, 1920), LANDSCAPE: (1920, 1080)}
EXPORT_FPS = 30

Span = tuple[float, float]


class PlanError(Exception):
    """The plan cannot be made; the message says why."""


@dataclass(frozen=True)
class PlanRow:
    """One clip to cut, in plan.csv column order."""

    film_id: str
    recipe: str
    orientation: str
    audio: str
    target_length_s: float
    speed: float
    source_span_s: float
    true_start_seconds: float | None  # None: picked by hand
    in_catalogue: bool
    content: str  # blank, for the user to fill


PLAN_COLUMNS = tuple(f.name for f in fields(PlanRow))


# ---------------------------------------------------------------------------
# Free spans
# ---------------------------------------------------------------------------


def free_spans(segment_starts: list[float], end_s: float, margin_s: float,
               opening_s: float = MARGIN_SECONDS) -> list[Span]:
    """Stretches of [opening_s, end_s] at least margin_s from every segment.

    A segment covers [start, start + CLIP_DURATION_SECONDS].
    """
    spans, low = [], opening_s
    for start in sorted(segment_starts):
        high = min(start - margin_s, end_s)
        if high > low:
            spans.append((low, high))
        low = max(low, start + CLIP_DURATION_SECONDS + margin_s)
    if end_s > low:
        spans.append((low, end_s))
    return spans


def subtract_span(spans: list[Span], taken: Span) -> list[Span]:
    """spans without the taken stretch."""
    rest = []
    for low, high in spans:
        pieces = ((low, min(high, taken[0])), (max(low, taken[1]), high))
        rest += [piece for piece in pieces if piece[1] > piece[0]]
    return rest


def inside_a_span(spans: list[Span], start_s: float, end_s: float) -> bool:
    """True when [start_s, end_s] lies within one span."""
    return any(low - FLOAT_SLACK_S <= start_s and end_s <= high + FLOAT_SLACK_S
               for low, high in spans)


def longest_s(spans: list[Span]) -> float:
    return max((high - low for low, high in spans), default=0.0)


def film_end_s(film_id: str, duration: float) -> float:
    """Where this set's clips must end: credits, closing card or end of file."""
    return min(story_end(film_id, duration), REALWORLD_END_S.get(film_id, duration))


def film_free_spans(film_id: str, starts: dict[str, list[float]], duration: float,
                    opening_s: float = MARGIN_SECONDS) -> list[Span]:
    """Free spans of one film of the set. The checker uses this too."""
    margin = FILM_MARGIN_S.get(film_id, SEGMENT_MARGIN_S)
    return free_spans(starts.get(film_id, []), film_end_s(film_id, duration), margin, opening_s)


def segment_starts_by_film(manifest: Path = MANIFEST_PATH) -> dict[str, list[float]]:
    """Every dev and test segment start, per film."""
    starts: dict[str, set[float]] = {}
    for split in ("dev", "test"):
        for row in load_manifest(manifest, split):
            starts.setdefault(row.film_id, set()).add(row.true_start_s)
    return {film: sorted(values) for film, values in starts.items()}


# ---------------------------------------------------------------------------
# Seeded choices
# ---------------------------------------------------------------------------


def planned_audio(recipe: str, source_has_audio: bool) -> str:
    """The recipe's audio; 'none' instead of 'original' for a silent source file."""
    audio = RECIPES[recipe].audio
    return NO_AUDIO if audio == ORIGINAL and not source_has_audio else audio


def assign_files(group: str, seed: int) -> dict[str, str]:
    """recipe -> source file of the group, each used MIN_CLIPS_PER_EPISODE times or more."""
    rng = clip_rng(group, seed, "files")
    films = GROUPS[group]
    if len(films) == 1:
        return {recipe: films[0] for recipe in RECIPES}
    chosen = list(films) * MIN_CLIPS_PER_EPISODE
    chosen += [films[i] for i in rng.integers(len(films), size=len(RECIPES) - len(chosen))]
    return {recipe: chosen[i] for recipe, i in zip(RECIPES, rng.permutation(len(chosen)))}


def choose_long_rows(files: dict[tuple[str, str], str], spans: dict[str, list[Span]],
                     seed: int) -> set[tuple[str, str]]:
    """(group, recipe) of the N_LONG_ROWS rows of 20-30 s, among those that can fit."""
    need = LONG_LENGTH_S[0] + 2 * PLACEMENT_PAD_S
    candidates = [key for key, film in sorted(files.items())
                  if RECIPES[key[1]].may_be_long and longest_s(spans[film]) >= need]
    if len(candidates) < N_LONG_ROWS:
        raise PlanError(f"only {len(candidates)} rows can hold a {LONG_LENGTH_S[0]:g} s clip")
    picked = clip_rng("realworld_plan", seed, "long").choice(
        len(candidates), size=N_LONG_ROWS, replace=False)
    return {candidates[i] for i in picked}


def draw_length(rng: np.random.Generator, bounds: tuple[float, float], room_s: float) -> float:
    """A seeded length in whole LENGTH_STEP_S within bounds that fits room_s."""
    low = round(bounds[0] / LENGTH_STEP_S)
    high = int(min(bounds[1], room_s) / LENGTH_STEP_S + FLOAT_SLACK_S)
    if high < low:
        raise PlanError(f"no room for {bounds[0]:g} s (free: {room_s:.1f} s)")
    return round(int(rng.integers(low, high + 1)) * LENGTH_STEP_S, 1)


def place(rng: np.random.Generator, spans: list[Span], span_s: float) -> float:
    """A start uniform over every place span_s fits, PLACEMENT_PAD_S from span ends."""
    options = [(low + PLACEMENT_PAD_S, high - PLACEMENT_PAD_S - span_s) for low, high in spans]
    options = [(low, high) for low, high in options if high >= low]
    if not options:
        raise PlanError(f"no free span holds {span_s:g} s")
    offset = rng.uniform(0, sum(high - low for low, high in options))
    for low, high in options:
        if offset <= high - low:
            break
        offset -= high - low
    return round(min(low + offset, high), START_DECIMALS)


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------


def _placement_order(key: tuple[str, str], long_rows: set[tuple[str, str]]) -> tuple:
    """Rows that need the most room first, hand-picked ones last."""
    recipe = key[1]
    return (RECIPES[recipe].by_hand, key not in long_rows, recipe != SPEED_RECIPE, recipe)


def _plan_row(film: str, recipe: str, is_long: bool, spans: list[Span], has_audio: bool,
              seed: int) -> PlanRow:
    """One row, placed in what is left of the film's free spans."""
    spec, rng = RECIPES[recipe], clip_rng(film, seed, recipe)
    if recipe == SPEED_RECIPE:
        speed = float(rng.choice(SPEEDS))
        length, source_s = round(SPEED_SOURCE_S / speed, START_DECIMALS), SPEED_SOURCE_S
    else:
        speed = NORMAL_SPEED
        room = longest_s(spans) - 2 * PLACEMENT_PAD_S
        length = draw_length(rng, LONG_LENGTH_S if is_long else spec.length_s, room)
        source_s = length
    start = None if spec.by_hand else place(rng, spans, source_s)
    return PlanRow(film, recipe, spec.orientation, planned_audio(recipe, has_audio), length,
                   speed, source_s, start, film in INDEXED_FILMS, "")


def build_plan(spans: dict[str, list[Span]], has_audio: dict[str, bool],
               seed: int) -> list[PlanRow]:
    """All rows, in group then recipe order. Spans of one film never overlap."""
    files = {(group, recipe): film for group in GROUPS
             for recipe, film in assign_files(group, seed).items()}
    long_rows = choose_long_rows(files, spans, seed)
    left = dict(spans)
    rows = {}
    for key in sorted(files, key=lambda k: _placement_order(k, long_rows)):
        film = files[key]
        try:
            row = _plan_row(film, key[1], key in long_rows, left[film], has_audio[film], seed)
        except PlanError as exc:
            raise PlanError(f"{film} {key[1]}: {exc}") from None
        if row.true_start_seconds is not None:
            end = row.true_start_seconds + row.source_span_s
            left[film] = subtract_span(left[film], (row.true_start_seconds, end))
        rows[key] = row
    ordered = [rows[(group, recipe)] for group in GROUPS for recipe in RECIPES]
    assert len(ordered) == CLIP_COUNT
    return ordered


def write_plan(rows: list[PlanRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(PLAN_COLUMNS)
        for row in rows:
            values = ["" if v is None else v for v in astuple(row)]
            writer.writerow([str(v).lower() if isinstance(v, bool) else v for v in values])


def load_plan(path: Path) -> list[PlanRow]:
    """Read plan.csv back (the checker compares the manifest with it)."""
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == PLAN_COLUMNS, (
            f"plan columns {reader.fieldnames} != {list(PLAN_COLUMNS)}")
        return [PlanRow(r["film_id"], r["recipe"], r["orientation"], r["audio"],
                        float(r["target_length_s"]), float(r["speed"]),
                        float(r["source_span_s"]),
                        float(r["true_start_seconds"]) if r["true_start_seconds"] else None,
                        r["in_catalogue"] == "true", r["content"])
                for r in reader]


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def table(name: str, columns: str, rows: list[str]) -> list[str]:
    return [f"{name}[{len(rows)}]{{{columns}}}:"] + [f"  {row}" for row in rows]


def spans_lines(spans: dict[str, list[Span]]) -> list[str]:
    return table("free_spans", "film_id,from_s,to_s,length_s",
                 [f"{film},{low:.3f},{high:.3f},{high - low:.1f}"
                  for film, pairs in spans.items() for low, high in pairs])


def free_lines(spans: dict[str, list[Span]]) -> list[str]:
    return table("free", "film_id,free_s,spans,longest_s",
                 [f"{film},{sum(b - a for a, b in pairs):.1f},{len(pairs)},{longest_s(pairs):.1f}"
                  for film, pairs in spans.items()])


def export_lines() -> list[str]:
    note = {PORTRAIT: "", LANDSCAPE: " (or the source's size if smaller)"}
    return table("export", "orientation,size,fps,format",
                 [f"{o},{w}x{h}{note[o]},{EXPORT_FPS},H.264 MP4"
                  for o, (w, h) in EXPORT_SIZES.items()])


def plan_lines(rows: list[PlanRow]) -> list[str]:
    """Rows per film and recipe, the long and R6 rows, and the totals."""
    films = list(dict.fromkeys(film for group in GROUPS.values() for film in group))
    per_film = []
    for film in films:
        recipes = [r.recipe for r in rows if r.film_id == film]
        per_film.append(f"{film},{len(recipes)},{' '.join(recipes)}")
    lines = table("rows", "film_id,n,recipes", per_film)
    lines += table("long_rows", "film_id,recipe,target_length_s",
                   [f"{r.film_id},{r.recipe},{r.target_length_s:.1f}" for r in rows
                    if RECIPES[r.recipe].may_be_long and r.target_length_s >= LONG_LENGTH_S[0]])
    lines += table("speed_rows", "film_id,speed,target_length_s",
                   [f"{r.film_id},{r.speed:g},{r.target_length_s:.1f}" for r in rows
                    if r.recipe == SPEED_RECIPE])
    by_hand = sum(r.true_start_seconds is None for r in rows)
    return lines + [f"total: {len(rows)} clips", f"seeded_starts: {len(rows) - by_hand}",
                    f"starts_by_hand: {by_hand} (R2 and R8; fill true_start_seconds and content)"]


def help_lines() -> list[str]:
    return ["help[2]:", "  Run `.venv/bin/python scripts/realworld_plan.py --spans` to list "
            "the free spans (for R2 and R8)",
            "  Run `.venv/bin/python scripts/check_realworld_set.py` once the clips are cut"]


def print_error(message: str, fix: str) -> int:
    print(f"error: {message}\nhelp[1]:\n  {fix}")
    return 1


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plan the cuts of the real-world clip set.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--rebuild", action="store_true", help="replace an existing plan")
    parser.add_argument("--spans", action="store_true", help="list free spans, write nothing")
    parser.add_argument("--plan", type=Path, default=PLAN_PATH)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.plan.exists() and not (args.rebuild or args.spans):
        return print_error(f"{args.plan} already exists",
                           "Pass --rebuild to replace it (only before any clip is cut)")
    try:
        starts = segment_starts_by_film()
        paths = {film: raw_film_path(film) for film in GROUP_OF}
        spans = {film: film_free_spans(film, starts, film_duration(path))
                 for film, path in paths.items()}
        if args.spans:
            print("\n".join(spans_lines(spans) + help_lines()))
            return 0
        has_audio = {film: media.has_audio(path) for film, path in paths.items()}
        rows = build_plan(spans, has_audio, args.seed)
    except (PlanError, OSError, RuntimeError) as exc:
        return print_error(str(exc), "Check data/raw/ and data/manifest.csv")
    write_plan(rows, args.plan)
    lines = [f"plan: {args.plan} seed={args.seed}"] + free_lines(spans) + plan_lines(rows)
    print("\n".join(lines + export_lines() + help_lines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
