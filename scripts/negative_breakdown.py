#!/usr/bin/env python3
"""Negative queries per film and per path, and the replacement tracks they use.

Run from the project root:

    .venv/bin/python scripts/negative_breakdown.py <queries_csv> [--before <old_queries_csv>]

<queries_csv> is a `sceneit evaluate` per-query CSV. For each negative film
of its split (in_catalogue = false), and for all of them combined, per path
(audio; video landscape; video portrait): n, false-accept rate with its
Wilson 95% interval under the fusion rule's per-path acceptance (sceneit.fusion,
the thresholds that go with the CSV: evaluate.csv_rule), the highest raw
confidence, and the highest score the fusion judges (evaluate.judged_score:
confidence, or other_films for portrait video; 0 for an invalid line).

Then the replacement tracks (data/audio/) used by the negative resound
clips: one row per track with its clip count. With --before, also how many
of those clips are in the older CSV, so old and new can be told apart.
Reads CSVs and the manifest only; no clip is queried.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from sceneit import evaluate
from sceneit import fusion

AUDIO_DIR = Path("data/audio")
RESOUND = "resound"
ALL_FILMS = "all"

# (row name, path, portrait filter: None = any orientation)
PATH_GROUPS = (
    ("audio", evaluate.AUDIO, None),
    ("video_landscape", evaluate.VIDEO, False),
    ("video_portrait", evaluate.VIDEO, True),
)


def highest_confidence(records: list[evaluate.QueryRecord], path: str) -> float | None:
    values = [r.path(path).confidence for r in records
              if r.path(path).eligible and r.path(path).confidence is not None]
    return max(values) if values else None


def highest_score(records: list[evaluate.QueryRecord], path: str) -> float | None:
    values = [evaluate.judged_score(r, path) for r in records]
    values = [v for v in values if v is not None]
    return max(values) if values else None


def _value_text(value: float | None) -> str:
    return evaluate.NOT_AVAILABLE if value is None else f"{value:.4f}"


def group_row(film: str, name: str, records: list[evaluate.QueryRecord], path: str,
              thresholds: fusion.Thresholds) -> str:
    """'film,path,n,false_accept[lo-hi],max_confidence,max_score' for one group."""
    summary = evaluate.summarise_group(name, records, path, thresholds)
    fa = summary.false_accept
    return (f"  {film},{name},{fa.n},{evaluate.format_proportion(fa)},"
            f"{_value_text(highest_confidence(records, path))},"
            f"{_value_text(highest_score(records, path))}")


def film_rows(records: list[evaluate.QueryRecord],
              thresholds: fusion.Thresholds) -> list[str]:
    films = sorted({r.row.film_id for r in records})
    lines = []
    for film in films + [ALL_FILMS]:
        chosen = [r for r in records if film == ALL_FILMS or r.row.film_id == film]
        for name, path, portrait in PATH_GROUPS:
            group = [r for r in chosen if portrait is None or r.portrait is portrait]
            lines.append(group_row(film, name, group, path, thresholds))
    return lines


def track_stems(audio_dir: Path = AUDIO_DIR) -> list[str]:
    """Track names as distort.py writes them into file names (spaces → _)."""
    tracks = sorted(audio_dir.glob("*.mp3")) + sorted(audio_dir.glob("*.wav"))
    return [t.stem.replace(" ", "_") for t in tracks]


def track_of(clip: Path, stems: list[str]) -> str:
    """The replacement track a resound clip's file name ends with."""
    found = [s for s in stems if clip.stem.endswith(s)]
    assert len(found) == 1, f"{clip.name}: tracks {found}"
    return found[0]


def track_rows(records: list[evaluate.QueryRecord], stems: list[str],
               before_paths: set[str]) -> list[str]:
    """'track,clips,in_before' per track used, most clips first, then name."""
    counts: dict[str, list[int]] = {}
    for r in records:
        if RESOUND in r.row.distortion_type.split(evaluate.STACK_SEPARATOR):
            cell = counts.setdefault(track_of(r.row.path, stems), [0, 0])
            cell[0] += 1
            cell[1] += r.row.path.as_posix() in before_paths
    ordered = sorted(counts.items(), key=lambda item: (-item[1][0], item[0]))
    return [f"  {track},{clips},{old}" for track, (clips, old) in ordered]


def report(queries_csv: Path, manifest: Path, before_csv: Path | None) -> str:
    split, rule = _split_of(queries_csv), evaluate.csv_rule(queries_csv)
    thresholds = rule.thresholds
    rows = evaluate.load_manifest(manifest, split)
    film_audio = evaluate.source_has_audio(r.film_id for r in rows)
    records = evaluate.read_queries_csv(queries_csv, rows, film_audio)
    negatives = [r for r in records if not r.row.in_catalogue]
    before_paths = _paths(before_csv) if before_csv else set()
    tracks = track_rows(negatives, track_stems(), before_paths)
    per_film = film_rows(negatives, thresholds)
    resound_clips = sum(int(line.split(",")[1]) for line in tracks)
    lines = [
        f"negatives: {len(negatives)} split={split}",
        f"thresholds: audio={thresholds.audio} video={thresholds.landscape} "
        f"portrait={thresholds.portrait}",
        rule.text(),
        f"false_accept_by_film[{len(per_film)}]{{film,path,n,false_accept,max_confidence,max_score}}:",
        *per_film,
        f"resound_clips: {resound_clips}",
        f"distinct_tracks: {len(tracks)} of {len(track_stems())} in {AUDIO_DIR.as_posix()}",
        f"tracks[{len(tracks)}]{{track,clips,in_before}}:",
        *tracks,
        f"queries_csv: {queries_csv.as_posix()}",
        f"before_csv: {before_csv.as_posix() if before_csv else 'none'}",
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ]
    return "\n".join(lines) + "\n"


def _paths(csv_path: Path) -> set[str]:
    with csv_path.open(newline="") as fh:
        return {row["path"] for row in csv.DictReader(fh)}


def _split_of(queries_csv: Path) -> str:
    """The split a queries CSV is named after (<date>_<HHMM>_<split>_queries.csv)."""
    split = queries_csv.stem.removesuffix("_queries").rsplit("_", 1)[-1]
    assert split in ("dev", "test"), queries_csv
    return split


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("--before", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.csv"))
    args = parser.parse_args()
    print(report(args.queries_csv, args.manifest, args.before), end="")


if __name__ == "__main__":
    main()
