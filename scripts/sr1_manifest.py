"""The practice screen recordings: layouts, who is in which half, one row per clip (task SR-1).

Shared by make_sr1_recordings.py (writes the manifest), preview_sr1.py,
find_video_box.py, measure_sr1.py and sr1_report.py (read it).

Layouts: A iPhone reel, A0 the same without overlays, B tall Android, C 9:16
phone, D landscape clip in a reel, E as D over a blurred copy, F feed post,
G saved 9:16 file with black bars, H the same over a blurred copy.
"""
from __future__ import annotations

import json
import shutil
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np

from sceneit.config import DEFAULT_SEED
from sceneit.manifest import MANIFEST_PATH as DEV_MANIFEST, load_manifest
from sceneit.seeding import clip_rng

SET_DIR = Path("data/sr1")
CLIPS_DIR = SET_DIR / "clips"
SOUNDS_DIR = SET_DIR / "sound"
MANIFEST_PATH = SET_DIR / "manifest.csv"
SPLIT = "dev"

LAYOUTS = ("A", "A0", "B", "C", "D", "E", "F", "G", "H")
PORTRAIT_LAYOUTS = ("A", "A0", "B", "C")     # a 9:16 crop of the film; the others show it whole
OUTSIDER_LAYOUTS = tuple(name for name in LAYOUTS if name != "A0")
OUTSIDER_SHARE = 2     # an outsider segment is in 1 of every 2 layouts: 4 of 8

# Layouts the box finder must never be designed on (the user's rule).
UNSEEN_LAYOUTS = ("B", "H")
DESIGN, HELD_OUT, UNSEEN = "design", "held_out", "unseen_layout"
GROUPS = (DESIGN, HELD_OUT, UNSEEN)

# Catalogue films with black borders of their own, which the index contains.
BORDER_FILMS = ("the_immigrant", "felix_busts_a_bubble", "one_week")

LANDSCAPE_SOURCE, PORTRAIT_SOURCE = "clean", "crop916c"

MIN_FREE_BYTES = 4 * 1000 ** 3   # the user's rule: stop below 4 GB of free disk
MAX_SET_BYTES = 1000 ** 3        # the user's rule: the set is at most 1 GB


class Box(NamedTuple):
    """A rectangle in screen pixels: left, top, width, height."""

    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Segment:
    """One 10 s stretch of a dev film, with the two dev clips cut from it."""

    film_id: str
    start_s: float
    in_catalogue: bool
    clean: Path
    portrait: Path
    half: str      # DESIGN or HELD_OUT

    @property
    def name(self) -> str:
        return f"{self.film_id}_{self.start_s:.1f}s"

    def source(self, layout: str) -> Path:
        return self.portrait if layout in PORTRAIT_LAYOUTS else self.clean


@dataclass(frozen=True)
class Recording:
    """One manifest row. The box is the film frame as displayed, its own borders
    included; inner is the picture inside those borders. above/below: how many
    screen pixels the clip leaves free there, and what fills them."""

    path: str
    layout: str
    film_id: str
    true_start_s: float
    in_catalogue: bool
    split: str
    half: str
    source: str
    sound: str        # one file per segment; empty when the film has no sound track
    screen_w: int
    screen_h: int
    box_x: int
    box_y: int
    box_w: int
    box_h: int
    inner_x: int
    inner_y: int
    inner_w: int
    inner_h: int
    above_px: int
    above_fill: str
    below_px: int
    below_fill: str
    look: str         # JSON: every drawn parameter
    licence: str

    def __post_init__(self) -> None:
        assert self.layout in LAYOUTS and self.split == SPLIT, self.path
        assert self.above_px == self.box_y, self
        assert self.above_px + self.box_h + self.below_px == self.screen_h, self
        assert bool(self.above_px) == bool(self.above_fill), self
        assert bool(self.below_px) == bool(self.below_fill), self

    @property
    def screen(self) -> Box:
        return Box(0, 0, self.screen_w, self.screen_h)

    @property
    def box(self) -> Box:
        return Box(self.box_x, self.box_y, self.box_w, self.box_h)

    @property
    def inner(self) -> Box:
        return Box(self.inner_x, self.inner_y, self.inner_w, self.inner_h)

    @property
    def segment(self) -> str:
        return f"{self.film_id}_{self.true_start_s:.1f}s"

    @property
    def group(self) -> str:
        """How the finder's result on this clip may be read."""
        return UNSEEN if self.layout in UNSEEN_LAYOUTS else self.half

    @property
    def parameters(self) -> dict:
        return json.loads(self.look)


def design_set(recordings: list[Recording]) -> list[Recording]:
    """The only recordings the finder's constants may be picked on."""
    return [r for r in recordings if r.group == DESIGN]


# ---------------------------------------------------------------------------
# Disk
# ---------------------------------------------------------------------------


class DiskFullError(RuntimeError):
    """Less than MIN_FREE_BYTES of disk is free."""


def check_free_space(folder: Path = Path(".")) -> None:
    """Raise DiskFullError when the Mac has less than MIN_FREE_BYTES of disk free."""
    free = shutil.disk_usage(folder).free
    if free < MIN_FREE_BYTES:
        raise DiskFullError(f"only {free / 1e9:.1f} GB of disk is free, below the "
                            f"{MIN_FREE_BYTES / 1e9:.0f} GB limit; stopped")


# ---------------------------------------------------------------------------
# Segments and halves (seeded)
# ---------------------------------------------------------------------------


def shuffled(items: list, name: str, seed: int) -> list:
    order = clip_rng(name, seed, "sr1").permutation(len(items))
    return [items[int(i)] for i in order]


def design_count(segments: int) -> int:
    """3 of 5 catalogue segments, 10 of 20 or 4 of 7 outsider segments."""
    return (segments + 1) // 2


def load_segments(seed: int = DEFAULT_SEED, manifest: Path = DEV_MANIFEST) -> list[Segment]:
    """Every dev segment, in film order, each film split over the two halves by seed."""
    clips: dict[tuple[str, float, bool], dict[str, Path]] = defaultdict(dict)
    for row in load_manifest(manifest, SPLIT):
        if row.distortion_type in (LANDSCAPE_SOURCE, PORTRAIT_SOURCE):
            clips[row.film_id, row.true_start_s, row.in_catalogue][row.distortion_type] = row.path
    by_film: dict[str, list[float]] = defaultdict(list)
    for film, start, _ in sorted(clips):
        by_film[film].append(start)
    design = {(film, start) for film, starts in by_film.items()
              for start in shuffled(starts, f"half:{film}", seed)[:design_count(len(starts))]}
    return [Segment(film, start, known, paths[LANDSCAPE_SOURCE], paths[PORTRAIT_SOURCE],
                    DESIGN if (film, start) in design else HELD_OUT)
            for (film, start, known), paths in sorted(clips.items())]


def _half_of_layouts(rng: np.random.Generator) -> tuple[str, ...]:
    count = len(OUTSIDER_LAYOUTS) // OUTSIDER_SHARE
    picked = set(rng.choice(len(OUTSIDER_LAYOUTS), count, replace=False).tolist())
    return tuple(name for i, name in enumerate(OUTSIDER_LAYOUTS) if i in picked)


def outsider_layouts(segments: list[Segment], seed: int = DEFAULT_SEED) -> dict[str, tuple[str, ...]]:
    """segment name -> its 4 layouts. Within one film and half, the segments are taken
    two by two and the second gets the layouts the first did not: every pair covers
    each layout once."""
    groups: dict[tuple[str, str], list[Segment]] = defaultdict(list)
    for s in segments:
        assert not s.in_catalogue, s
        groups[s.film_id, s.half].append(s)
    out = {}
    for (film, half), members in sorted(groups.items()):
        rng = clip_rng(f"layouts:{film}:{half}", seed, "sr1")
        for n, segment in enumerate(shuffled(members, f"pairs:{film}:{half}", seed)):
            first = _half_of_layouts(rng) if n % 2 == 0 else first
            out[segment.name] = first if n % 2 == 0 else tuple(
                name for name in OUTSIDER_LAYOUTS if name not in first)
    return out


def clip_list(segments: list[Segment], seed: int = DEFAULT_SEED) -> list[tuple[str, Segment]]:
    """(layout, segment) of every recording, layout by layout."""
    dealt = outsider_layouts([s for s in segments if not s.in_catalogue], seed)
    return [(layout, s) for layout in LAYOUTS for s in segments
            if s.in_catalogue or layout in dealt[s.name]]
