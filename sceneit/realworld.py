"""The real-world clip set: its manifest reader and its seal (docs/real_world_set.md).

Moved here unchanged from scripts/check_realworld_set.py (2026-12-03), which
imports it back, so that `sceneit evaluate --split realworld` reads the same
rows and checks the same checksums as the checker that froze the set.
Standard library and sceneit.manifest only: the set's own scripts import this
and must never reach the matcher.
"""
from __future__ import annotations

import csv
import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

from sceneit.manifest import MANIFEST_COLUMNS

REALWORLD_DIR = Path("data/realworld")
PLAN_PATH = REALWORLD_DIR / "plan.csv"
MANIFEST_PATH = REALWORLD_DIR / "manifest.csv"
CLIPS_DIR = REALWORLD_DIR / "clips"
CHECKSUMS_PATH = Path("docs/realworld_checksums.txt")

# The project's manifest columns, then the spec's extra ones.
EXTRA_COLUMNS = ("recipe", "speed", "orientation", "audio", "content", "notes")
REALWORLD_COLUMNS = MANIFEST_COLUMNS + EXTRA_COLUMNS
SPLIT = "realworld"

HASH_BLOCK_BYTES = 1 << 20
SHA256_HEX_LENGTH = 64
CHECKSUM_SEPARATOR = "  "  # between digest and path, as `shasum -a 256` writes it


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


# ---------------------------------------------------------------------------
# The seal: sha256 per clip, plan and manifest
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


def read_checksums(path: Path) -> dict[str, str]:
    """checksum_lines' format back: {path as written: sha256}."""
    entries = {}
    for line in path.read_text().splitlines():
        digest, separator, name = line.partition(CHECKSUM_SEPARATOR)
        assert separator and len(digest) == SHA256_HEX_LENGTH, f"{path}: bad line {line!r}"
        entries[name] = digest
    return entries


def seal_errors(checksums_path: Path, manifest_path: Path, rows: list[Row]) -> list[str]:
    """Why the frozen set cannot be trusted; empty when every checksum holds.

    Every listed file must exist with its sha256; the manifest, the plan next to
    it and every manifest clip must be listed, and nothing else.
    """
    if not checksums_path.is_file():
        return [f"{checksums_path} not found: the set is not frozen"]
    listed = read_checksums(checksums_path)
    errors = []
    for name, digest in sorted(listed.items()):
        if not Path(name).is_file():
            errors.append(f"{name}: listed in {checksums_path} but missing")
        elif sha256_of(Path(name)) != digest:
            errors.append(f"{name}: sha256 differs from {checksums_path}")
    required = {manifest_path.as_posix(), (manifest_path.parent / PLAN_PATH.name).as_posix()}
    clips = {row.path.as_posix() for row in rows}
    errors += [f"{name}: not in {checksums_path}"
               for name in sorted((required | clips) - listed.keys())]
    errors += [f"{name}: frozen but not in {manifest_path}"
               for name in sorted(listed.keys() - required - clips)]
    return errors
