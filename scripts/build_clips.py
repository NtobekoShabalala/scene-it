#!/usr/bin/env python3
"""Cut clean query clips from the catalogue films and write data/manifest.csv.

Run from the project root:

    .venv/bin/python scripts/build_clips.py

Each film in data/raw/ is never modified. Output clips go to data/distorted/.
The manifest is written fresh; delete data/manifest.csv first if you need to
rebuild.

    .venv/bin/python scripts/build_clips.py --add-negative-segments

brings each negative film (in_catalogue = false) up to the segments of
ingest.negative_segment_starts, the one rule for negatives, which a fresh
build uses too: the 4 evenly spaced starts first, then fill_segment_starts up
to N_SEGMENTS_NEGATIVE_MAX. A film with no rows yet gets all of them.
Existing clips and manifest rows are never touched: new clean rows are
appended. Run scripts/apply_distortions.py
afterwards for their distorted versions. A re-run adds nothing.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sceneit.ingest import (
    CLIP_DURATION_SECONDS,
    clip_specs_for_film,
    negative_segment_starts,
    cut_clip,
    CATALOGUE,
    film_duration,
    raw_film_path,
)

# A film's licence until it is confirmed in docs/sources.md.
DEFAULT_LICENCE = "unverified"

# Licences confirmed by the user, written to the manifest. See docs/sources.md.
LICENCES = {
    "night_of_the_living_dead": "public domain (US)",
    "mclintock": "public domain (US)",
    "his_girl_friday": "public domain (US)",
}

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
    # Read off frames sampled every 4 s on 2026-11-29, before any results on
    # these films: the last frame before end-credit text or "The End".
    "night_of_the_living_dead": 5649.0,
    "mclintock": 7586.0,
    "his_girl_friday": 5480.0,
}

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


def _clip_path(film_id: str, start_s: float) -> Path:
    return OUT_DIR / f"{film_id}_{start_s:.1f}s_clean.mp4"


def story_end(film_id: str, duration: float) -> float:
    """Where segments must end: the credits start, or the end of the file."""
    return min(duration, CREDITS_START_SECONDS.get(film_id, duration))


def _clean_row(film_id: str, start_s: float, in_catalogue: bool, split: str,
               licence: str) -> dict:
    return {
        "path": str(_clip_path(film_id, start_s)),
        "film_id": film_id,
        "true_start_seconds": start_s,
        "distortion_type": "clean",
        "in_catalogue": "true" if in_catalogue else "false",
        "split": split,
        "licence": licence,
    }


def film_licence(film_id: str) -> str:
    return LICENCES.get(film_id, DEFAULT_LICENCE)


def new_negative_rows(manifest_rows: list[dict], story_ends: dict[str, float]) -> list[dict]:
    """Clean manifest rows for the missing segments of every negative film.

    story_ends maps film_id to its story end. A film's starts are those of
    ingest.negative_segment_starts; its existing ones must be among them.
    Split and licence are copied from the film's existing clean rows, or come
    from the catalogue and LICENCES for a film with none. Rows come in
    catalogue order, then start order.
    """
    rows = []
    for film in CATALOGUE:
        if film.in_catalogue:
            continue
        existing = [r for r in manifest_rows
                    if r["film_id"] == film.film_id and r["distortion_type"] == "clean"]
        split = existing[0]["split"] if existing else film.negative_split
        licence = existing[0]["licence"] if existing else film_licence(film.film_id)
        have = {float(r["true_start_seconds"]) for r in existing}
        wanted = negative_segment_starts(story_ends[film.film_id])
        assert have <= set(wanted), f"{film.film_id}: {sorted(have - set(wanted))} off the rule"
        for start in wanted:
            if start not in have:
                rows.append(_clean_row(film.film_id, start, False, split, licence))
    paths = [r["path"] for r in manifest_rows] + [r["path"] for r in rows]
    assert len(paths) == len(set(paths)), "a new clip path repeats an existing one"
    return rows


def add_negative_segments() -> None:
    """Cut the new negative segments and append their clean rows."""
    if not MANIFEST_PATH.exists():
        print(f"error: {MANIFEST_PATH} not found. Run without flags first.",
              file=sys.stderr)
        sys.exit(1)
    with MANIFEST_PATH.open(newline="") as fh:
        manifest_rows = list(csv.DictReader(fh))
    story_ends = {}
    for film in CATALOGUE:
        if not film.in_catalogue:
            duration = film_duration(raw_film_path(film.film_id))
            story_ends[film.film_id] = story_end(film.film_id, duration)
    rows = new_negative_rows(manifest_rows, story_ends)
    for row in rows:
        out = Path(row["path"])
        assert not out.exists(), f"{out} exists but is not in the manifest"
        print(f"  cutting {out.name} ...", file=sys.stderr)
        cut_clip(raw_film_path(row["film_id"]), out, row["true_start_seconds"])
    with MANIFEST_PATH.open("a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS).writerows(rows)
    for film_id in sorted({r["film_id"] for r in rows}):
        print(f"{film_id}: {sum(r['film_id'] == film_id for r in rows)} new segments",
              file=sys.stderr)
    print(f"done: {len(rows)} new clean clips appended to {MANIFEST_PATH}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add-negative-segments", action="store_true")
    args = parser.parse_args()
    if args.add_negative_segments:
        add_negative_segments()
        return

    if MANIFEST_PATH.exists():
        print(
            f"error: {MANIFEST_PATH} already exists. "
            "Delete it to rebuild.",
            file=sys.stderr,
        )
        sys.exit(1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []

    for film in CATALOGUE:
        film_id, in_catalogue = film.film_id, film.in_catalogue
        forced_split, licence = film.negative_split, film_licence(film_id)
        raw_path = raw_film_path(film_id)
        duration = film_duration(raw_path)
        film_end = story_end(film_id, duration)
        specs = clip_specs_for_film(film_id, film_end, in_catalogue, forced_split)

        if specs:
            last = specs[-1].start_s
            print(
                f"{film_id}: {duration:.1f}s  story_end={film_end:.1f}s  "
                f"last_clip={last:.1f}s  ends={last + CLIP_DURATION_SECONDS:.1f}s",
                file=sys.stderr,
            )

        for spec in specs:
            clip = _clip_path(spec.film_id, spec.start_s)
            print(f"  cutting {clip.name} ...", file=sys.stderr)
            cut_clip(raw_path, clip, spec.start_s)
            rows.append(_clean_row(spec.film_id, spec.start_s, spec.in_catalogue,
                                   spec.split, licence))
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
