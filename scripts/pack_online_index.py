#!/usr/bin/env python3
"""Pack the two indexes for the online matcher: the same rows in less than half the size.

Run from the project root:

    .venv/bin/python scripts/pack_online_index.py --out data/online

Writes data/online/audio_index.db and data/online/video_index.db, and the same two
compressed (.xz) for the branch matcher-index, from where the Dockerfile downloads them.
Prints the sha256 of each, for the Dockerfile. The indexes in data/ are only read.

How it is smaller, with nothing left out:

- audio: a hash row says which film by number, not by name, and the rows are stored in
  the order they are looked up in (WITHOUT ROWID), so no second copy is needed as an
  index. `hashes` is a view with the film's name back in, so the matcher's own SQL and
  its answers stay as they are.
- video: the same for the bands table. The hashes table is kept as it is.

Every table is compared with the original, row by row, before anything is printed.
"""
from __future__ import annotations

import argparse
import hashlib
import lzma
import shutil
import sqlite3
from pathlib import Path

from sceneit.index import DB_PATH
from sceneit.online import AUDIO_INDEX, INDEX_DIR, VIDEO_INDEX
from sceneit.video_index import VIDEO_DB_PATH

_FILMS = """
CREATE TABLE films (film_id TEXT PRIMARY KEY, duration_s REAL NOT NULL);
INSERT INTO films SELECT film_id, duration_s FROM source.films ORDER BY film_id;
"""

# CROSS JOIN: SQLite then always starts from the hashes, never from the film numbers.
AUDIO_SQL = _FILMS + """
CREATE TABLE film_numbers (number INTEGER PRIMARY KEY, film_id TEXT NOT NULL);
INSERT INTO film_numbers SELECT row_number() OVER (ORDER BY film_id), film_id FROM films;
CREATE TABLE packed_hashes (
    hash     INTEGER NOT NULL,
    film     INTEGER NOT NULL,
    t_anchor INTEGER NOT NULL,
    PRIMARY KEY (hash, film, t_anchor)
) WITHOUT ROWID;
INSERT INTO packed_hashes SELECT h.hash, n.number, h.t_anchor
    FROM source.hashes h JOIN film_numbers n ON n.film_id = h.film_id ORDER BY 1, 2, 3;
CREATE VIEW hashes AS SELECT p.hash, n.film_id, p.t_anchor
    FROM packed_hashes p CROSS JOIN film_numbers n ON n.number = p.film;
"""

VIDEO_SQL = _FILMS + """
CREATE TABLE hashes (
    id        INTEGER PRIMARY KEY,
    film_id   TEXT    NOT NULL,
    frame_no  INTEGER NOT NULL,
    window_no INTEGER NOT NULL,
    hash      INTEGER NOT NULL
);
INSERT INTO hashes SELECT id, film_id, frame_no, window_no, hash FROM source.hashes ORDER BY id;
CREATE TABLE bands (
    is_window  INTEGER NOT NULL,
    band_no    INTEGER NOT NULL,
    band_value INTEGER NOT NULL,
    hash_id    INTEGER NOT NULL,
    PRIMARY KEY (is_window, band_no, band_value, hash_id)
) WITHOUT ROWID;
INSERT INTO bands SELECT is_window, band_no, band_value, hash_id FROM source.bands
    ORDER BY 1, 2, 3, 4;
"""

# The columns the matcher reads, by table.
AUDIO_TABLES = {"films": "film_id, duration_s", "hashes": "hash, film_id, t_anchor"}
VIDEO_TABLES = {"films": "film_id, duration_s",
                "hashes": "id, film_id, frame_no, window_no, hash",
                "bands": "is_window, band_no, band_value, hash_id"}


def assert_same_rows(conn: sqlite3.Connection, tables: dict[str, str]) -> None:
    """Every table of the packed index has the rows of source, and no others."""
    for table, columns in tables.items():
        packed = conn.execute(f"SELECT {columns} FROM main.{table} ORDER BY {columns}")
        source = conn.execute(f"SELECT {columns} FROM source.{table} ORDER BY {columns}")
        for row, (ours, theirs) in enumerate(zip(packed, source, strict=True)):
            assert ours == theirs, f"{table} row {row}: {ours} is not {theirs}"


def pack(source: Path, target: Path, sql: str, tables: dict[str, str]) -> None:
    """Write target from source with sql, and check that they hold the same rows."""
    assert source.is_file(), f"no index at {source}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    conn = sqlite3.connect(target)
    try:
        conn.execute("ATTACH ? AS source", (str(source),))
        conn.executescript(sql)
        conn.commit()
        assert_same_rows(conn, tables)
        conn.execute("DETACH source")
        conn.execute("VACUUM")
    finally:
        conn.close()


def compress(path: Path) -> Path:
    packed = path.with_name(path.name + ".xz")
    with path.open("rb") as raw, lzma.open(packed, "wb") as out:
        shutil.copyfileobj(raw, out)
    return packed


def sha256_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--video-db", type=Path, default=VIDEO_DB_PATH)
    parser.add_argument("--out", type=Path, default=INDEX_DIR)
    args = parser.parse_args()
    pack(args.db, args.out / AUDIO_INDEX, AUDIO_SQL, AUDIO_TABLES)
    pack(args.video_db, args.out / VIDEO_INDEX, VIDEO_SQL, VIDEO_TABLES)
    files = [made for name in (AUDIO_INDEX, VIDEO_INDEX)
             for made in (args.out / name, compress(args.out / name))]
    print(f"files[{len(files)}]{{name,bytes,sha256}}:")
    for path in files:
        print(f"  {path.name},{path.stat().st_size},{sha256_of(path)}")


if __name__ == "__main__":
    main()
