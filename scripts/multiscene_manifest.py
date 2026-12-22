"""The multi-scene practice set's manifest: one CSV row per scene (task MS-1).

Shared by make_multiscene_clips.py (writes it), measure_multiscene.py and
multiscene_report.py (read it). A clip's own columns are repeated on each of
its scene rows, so every row can be read on its own.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

SET_DIR = Path("data/multiscene")
CLIPS_DIR = SET_DIR / "clips"
MANIFEST_PATH = SET_DIR / "manifest.csv"
SPLIT = "dev"

ONE_FILM, TWO_FILMS, NEGATIVE = "one_film", "two_films", "negative"
KINDS = (ONE_FILM, TWO_FILMS, NEGATIVE)

PORTRAIT, LANDSCAPE = "portrait", "landscape"
ORIENTATIONS = (PORTRAIT, LANDSCAPE)
# NO_AUDIO: "original" was asked for, but the film has no sound track.
ORIGINAL, REPLACED, MUTED, NO_AUDIO = "original", "replaced", "muted", "none"

# scene_order: does every film's footage appear in the order of the film?
FILM_ORDER, SHUFFLED = "film", "shuffled"
NO_ORDER = "none"   # no film has two scenes, so there is nothing to order

COLUMNS = ("path", "kind", "layout", "scene_count", "orientation", "audio", "scene_order",
           "same_shape", "scene_no", "clip_from_s", "clip_to_s", "film_id", "film_start_s",
           "crop_x", "in_catalogue", "split", "licence", "notes")
TIME_DECIMALS = 3


@dataclass(frozen=True)
class Scene:
    """One stretch of film inside a clip. speed is 1.0 in the practice set;
    dev single-scene clips use it for their speed changes."""

    film_id: str
    film_start_s: float
    clip_from_s: float
    clip_to_s: float
    crop_x: float | None = None   # portrait: left edge as a share of the free width
    speed: float = 1.0

    def __post_init__(self) -> None:
        assert self.clip_to_s > self.clip_from_s >= 0 and self.film_start_s >= 0, self

    @property
    def length_s(self) -> float:
        return self.clip_to_s - self.clip_from_s

    @property
    def film_end_s(self) -> float:
        return self.film_start_s + self.speed * self.length_s

    @property
    def offset_s(self) -> float:
        """Film time at clip time 0 on this scene's line: what start_s means."""
        return self.film_start_s - self.speed * self.clip_from_s


@dataclass(frozen=True)
class MultiClip:
    """One clip and its scenes in clip order."""

    path: Path
    kind: str
    layout: str              # "4" (one film), "2+2" (two films)
    orientation: str
    audio: str
    same_shape: bool | None  # two films: do they share a picture shape? else None
    in_catalogue: bool
    licence: str
    notes: str
    scenes: tuple[Scene, ...]

    @property
    def films(self) -> tuple[str, ...]:
        """The films shown, in order of first appearance."""
        return tuple(dict.fromkeys(s.film_id for s in self.scenes))

    @property
    def order(self) -> str:
        return scene_order(self.scenes)

    @property
    def length_s(self) -> float:
        return self.scenes[-1].clip_to_s


def scene_order(scenes) -> str:
    """FILM_ORDER, SHUFFLED, or NO_ORDER when no film has two scenes."""
    starts: dict[str, list[float]] = {}
    for scene in scenes:
        starts.setdefault(scene.film_id, []).append(scene.film_start_s)
    if all(len(s) == 1 for s in starts.values()):
        return NO_ORDER
    return FILM_ORDER if all(s == sorted(s) for s in starts.values()) else SHUFFLED


def _bool_text(value: bool | None) -> str:
    return "" if value is None else str(value).lower()


def _parse_bool(text: str) -> bool | None:
    return {"": None, "true": True, "false": False}[text]


def _scene_row(clip: MultiClip, number: int, scene: Scene) -> tuple:
    return (clip.path.as_posix(), clip.kind, clip.layout, len(clip.scenes), clip.orientation,
            clip.audio, clip.order, _bool_text(clip.same_shape), number,
            round(scene.clip_from_s, TIME_DECIMALS), round(scene.clip_to_s, TIME_DECIMALS),
            scene.film_id, round(scene.film_start_s, TIME_DECIMALS),
            "" if scene.crop_x is None else scene.crop_x, _bool_text(clip.in_catalogue),
            SPLIT, clip.licence, clip.notes)


def manifest_text(clips: list[MultiClip]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for clip in clips:
        writer.writerows(_scene_row(clip, n, s) for n, s in enumerate(clip.scenes, 1))
    return out.getvalue()


def _clip_from_rows(rows: list[dict[str, str]]) -> MultiClip:
    first = rows[0]
    scenes = tuple(Scene(r["film_id"], float(r["film_start_s"]), float(r["clip_from_s"]),
                         float(r["clip_to_s"]), float(r["crop_x"]) if r["crop_x"] else None)
                   for r in rows)
    clip = MultiClip(Path(first["path"]), first["kind"], first["layout"], first["orientation"],
                     first["audio"], _parse_bool(first["same_shape"]),
                     _parse_bool(first["in_catalogue"]), first["licence"], first["notes"], scenes)
    assert [int(r["scene_no"]) for r in rows] == list(range(1, len(rows) + 1)), clip.path
    assert int(first["scene_count"]) == len(rows) and first["scene_order"] == clip.order, clip.path
    assert {r["split"] for r in rows} == {SPLIT}, f"{clip.path}: only {SPLIT} clips belong here"
    return clip


def load_multiscene(path: Path = MANIFEST_PATH) -> list[MultiClip]:
    """Every clip of the manifest, in file order."""
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == COLUMNS, reader.fieldnames
        records = list(reader)
    clips = [_clip_from_rows(list(rows)) for _, rows in groupby(records, lambda r: r["path"])]
    assert len({c.path for c in clips}) == len(clips), "a clip's rows are not together"
    return clips
