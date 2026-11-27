#!/usr/bin/env python3
"""Cut clean query clips from the catalogue films and write data/manifest.csv.

Run from the project root:

    .venv/bin/python scripts/build_clips.py

Each film in data/raw/ is never modified. Output clips go to data/distorted/.
The manifest is written fresh; delete data/manifest.csv first if you need to
rebuild.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sceneit.ingest import (
    CLIP_DURATION_SECONDS,
    clip_specs_for_film,
    cut_clip,
    film_duration,
)

# Catalogue as fixed in docs/status.md. Never alter after seeing results.
# Columns: film_id, in_catalogue, forced_split (None for positive), licence
_CATALOGUE = [
    ("big_buck_bunny",       True,  None,   "unverified"),
    ("cosmos_laundromat",    True,  None,   "unverified"),
    ("tears_of_steel",       True,  None,   "unverified"),
    ("felix_busts_a_bubble", True,  None,   "unverified"),
    ("one_week",             True,  None,   "unverified"),
    ("the_immigrant",        True,  None,   "unverified"),
    ("the_skeleton_dance",   True,  None,   "unverified"),
    ("caminandes_llamigos",  False, "dev",  "unverified"),
    ("gertie_the_dinosaur",  False, "dev",  "unverified"),
    ("elephants_dream",      False, "test", "unverified"),
    ("le_squelette_joyeux",  False, "test", "unverified"),
]

# Where the story ends and end credits begin, in seconds of the raw file.
# Why: credits are text on a plain background and look alike across films, so
# clips cut from them test nothing about the fingerprint and can cause false
# wrong-film results. Read off frames sampled every 4 s on 2026-11-27, before
# any matching results existed. Films not listed have no end credits worth
# excluding; their segments run to the end of the file.
CREDITS_START_SECONDS = {
    "big_buck_bunny": 494.0,
    "cosmos_laundromat": 600.0,
    "tears_of_steel": 588.0,
    "elephants_dream": 568.0,
    "caminandes_llamigos": 136.0,
}

RAW_DIR = Path("data/raw")
OUT_DIR = Path("data/distorted")
MANIFEST_PATH = Path("data/manifest.csv")
MANIFEST_COLUMNS = [
    "path",
    "film_id",
    "true_start_seconds",
    "distortion_type",
    "in_catalogue",
    "split",
    "licence",
]


def _raw_path(film_id: str) -> Path:
    """Resolve the raw film path, checking .mp4 then .mpg."""
    for ext in (".mp4", ".mpg"):
        p = RAW_DIR / f"{film_id}{ext}"
        if p.exists():
            return p
    raise FileNotFoundError(
        f"No raw film found for {film_id!r} in {RAW_DIR}"
    )


def _clip_path(film_id: str, start_s: float) -> Path:
    return OUT_DIR / f"{film_id}_{start_s:.1f}s_clean.mp4"


def main() -> None:
    if MANIFEST_PATH.exists():
        print(
            f"error: {MANIFEST_PATH} already exists. "
            "Delete it to rebuild.",
            file=sys.stderr,
        )
        sys.exit(1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    for film_id, in_catalogue, forced_split, licence in _CATALOGUE:
        raw_path = _raw_path(film_id)
        duration = film_duration(raw_path)
        story_end = min(duration, CREDITS_START_SECONDS.get(film_id, duration))
        specs = clip_specs_for_film(film_id, story_end, in_catalogue, forced_split)

        if specs:
            last = specs[-1].start_s
            print(
                f"{film_id}: {duration:.1f}s  story_end={story_end:.1f}s  "
                f"last_clip={last:.1f}s  ends={last + CLIP_DURATION_SECONDS:.1f}s",
                file=sys.stderr,
            )

        for spec in specs:
            clip = _clip_path(spec.film_id, spec.start_s)
            print(f"  cutting {clip.name} ...", file=sys.stderr)
            cut_clip(raw_path, clip, spec.start_s)
            rows.append(
                {
                    "path": str(clip),
                    "film_id": spec.film_id,
                    "true_start_seconds": spec.start_s,
                    "distortion_type": "clean",
                    "in_catalogue": "true" if spec.in_catalogue else "false",
                    "split": spec.split,
                    "licence": licence,
                }
            )
            status = "indexed" if spec.in_catalogue else "negative"
            print(
                f"  {spec.split} {status} {spec.film_id} @{spec.start_s:.1f}s",
                file=sys.stderr,
            )

    with MANIFEST_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(
        f"done: {len(rows)} clips -> {MANIFEST_PATH}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
