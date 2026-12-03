"""Reading data/manifest.csv.

Kept apart from sceneit.evaluate so that scripts which must never reach the
matcher (the real-world clip set) can read the manifest without importing it.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

MANIFEST_PATH = Path("data/manifest.csv")

# Column order fixed by AGENTS.md; load_manifest refuses any other header.
MANIFEST_COLUMNS = (
    "path",
    "film_id",
    "true_start_seconds",
    "distortion_type",
    "in_catalogue",
    "split",
    "licence",
)


@dataclass(frozen=True)
class ManifestRow:
    """One query clip as listed in data/manifest.csv."""

    path: Path
    film_id: str
    true_start_s: float
    distortion_type: str
    in_catalogue: bool
    split: str
    # Playback speed against the source, when the manifest records it (the
    # real-world set, sceneit.realworld); None: it follows from distortion_type.
    speed: float | None = None


def _parse_bool(text: str) -> bool:
    assert text in ("true", "false"), f"expected true/false, got {text!r}"
    return text == "true"


def load_manifest(path: Path | str, split: str) -> list[ManifestRow]:
    """Read the manifest and return the rows whose split matches, in file order."""
    with Path(path).open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == MANIFEST_COLUMNS, (
            f"manifest columns {reader.fieldnames} != {list(MANIFEST_COLUMNS)}"
        )
        return [
            ManifestRow(
                path=Path(record["path"]),
                film_id=record["film_id"],
                true_start_s=float(record["true_start_seconds"]),
                distortion_type=record["distortion_type"],
                in_catalogue=_parse_bool(record["in_catalogue"]),
                split=record["split"],
            )
            for record in reader
            if record["split"] == split
        ]
