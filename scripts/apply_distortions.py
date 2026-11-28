#!/usr/bin/env python3
"""Apply all eight distortions to every clean clip in data/manifest.csv.

Run from the project root:

    .venv/bin/python scripts/apply_distortions.py

New rows are appended to data/manifest.csv; existing distorted files are
skipped (idempotent). Use --rebuild to delete all non-clean rows and their
files before regenerating.

Options:
  --rebuild          Delete all non-clean manifest rows and their files, then
                     rebuild from scratch.
  --audio-dir DIR    Directory of audio tracks for resound (default: data/audio).
  --seed INT         RNG seed (default: DEFAULT_SEED from sceneit.config).
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sceneit.config import DEFAULT_SEED
from sceneit.distort import DistortionPlan, plan_distortions
from sceneit.ingest import CLIP_DURATION_SECONDS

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


def _probe_duration(path: Path) -> float:
    """Return duration of an audio file in seconds via ffprobe."""
    import subprocess
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    return float(result.stdout.strip())


def _load_track_durations(audio_dir: Path) -> dict[Path, float]:
    """Probe all audio files in audio_dir once and return path → duration."""
    tracks = sorted(audio_dir.glob("*.mp3")) + sorted(audio_dir.glob("*.wav"))
    if not tracks:
        raise RuntimeError(f"No audio tracks found in {audio_dir}")
    durations: dict[Path, float] = {}
    for t in tracks:
        dur = _probe_duration(t)
        durations[t] = dur
        print(f"  track {t.name}: {dur:.1f}s", file=sys.stderr)
    return durations


def _read_manifest() -> list[dict]:
    with MANIFEST_PATH.open(newline="") as fh:
        return list(csv.DictReader(fh))


def _write_manifest(rows: list[dict]) -> None:
    with MANIFEST_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def _rebuild(rows: list[dict]) -> list[dict]:
    """Delete all non-clean files and return only the clean rows."""
    non_clean = [r for r in rows if r["distortion_type"] != "clean"]
    deleted_files = 0
    for row in non_clean:
        p = Path(row["path"])
        if p.exists():
            p.unlink()
            deleted_files += 1
    print(
        f"rebuild: removed {len(non_clean)} manifest rows, "
        f"deleted {deleted_files} files",
        file=sys.stderr,
    )
    return [r for r in rows if r["distortion_type"] == "clean"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--audio-dir", default="data/audio", type=Path)
    parser.add_argument("--seed", default=DEFAULT_SEED, type=int)
    args = parser.parse_args()

    if not MANIFEST_PATH.exists():
        print(
            f"error: {MANIFEST_PATH} not found. Run scripts/build_clips.py first.",
            file=sys.stderr,
        )
        sys.exit(1)

    rows = _read_manifest()

    if args.rebuild:
        rows = _rebuild(rows)
        _write_manifest(rows)

    # Build the set of (film_id, true_start_seconds, distortion_type) tuples
    # already in the manifest.  Keyed on semantic identity, not output filename,
    # so a change in data/audio/ (different track stem in the filename) does not
    # cause duplicate distortions.
    existing_keys: set[tuple] = {
        (r["film_id"], r["true_start_seconds"], r["distortion_type"])
        for r in rows
        if r["distortion_type"] != "clean"
    }

    print(f"probing audio tracks in {args.audio_dir} ...", file=sys.stderr)
    track_durations = _load_track_durations(args.audio_dir)

    clean_rows = [r for r in rows if r["distortion_type"] == "clean"]
    print(
        f"found {len(clean_rows)} clean clips; planning distortions ...",
        file=sys.stderr,
    )

    new_rows: list[dict] = []
    counts: dict[str, int] = {}

    for clean_row in clean_rows:
        plans: list[DistortionPlan] = plan_distortions(clean_row, args.seed, track_durations)

        for plan in plans:
            key = (clean_row["film_id"], clean_row["true_start_seconds"], plan.distortion_type)
            if key in existing_keys:
                continue
            print(f"  {plan.out_path.name}", file=sys.stderr)
            plan.apply_fn()
            new_row = {
                "path": str(plan.out_path),
                "film_id": clean_row["film_id"],
                "true_start_seconds": clean_row["true_start_seconds"],
                "distortion_type": plan.distortion_type,
                "in_catalogue": clean_row["in_catalogue"],
                "split": clean_row["split"],
                "licence": clean_row["licence"],
            }
            new_rows.append(new_row)
            existing_keys.add(key)
            counts[plan.distortion_type] = counts.get(plan.distortion_type, 0) + 1

    if new_rows:
        rows.extend(new_rows)
        _write_manifest(rows)

    # Summary
    print("", file=sys.stderr)
    if counts:
        print("new clips per distortion_type:", file=sys.stderr)
        for dtype, n in sorted(counts.items()):
            print(f"  {dtype}: {n}", file=sys.stderr)
    else:
        print("no new clips (all already present)", file=sys.stderr)
    total_new = sum(counts.values())
    print(
        f"done: {total_new} new clips added; manifest now has "
        f"{len(rows)} rows total",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
