#!/usr/bin/env python3
"""Add the films (film_id, duration_s) table to existing indexes (step F3a, one-off).

Run from the project root:

    .venv/bin/python scripts/add_film_durations.py --db data/audio_index.db --db data/video_index_stride4.db

For each index, first a backup copy is made with SQLite's online backup
into data/backup/<name>_<stamp>.db, and verified: every table of the
backup has the same row count as the index. Only then is the films table
created and every film of ingest.INDEXED_FILMS given its duration,
ingest.film_duration of its raw file: the same value a fresh build stores.

Idempotent: a film whose duration is already stored with the same value is
skipped and counted; a different stored value is an error.

Restore: copy the backup over the index (the backup path is printed), or
run `DROP TABLE films` on it: nothing else is changed.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from sceneit.film_durations import (DurationMismatchError, create_films_table,
                                    store_film_seconds)
from sceneit.ingest import INDEXED_FILMS, film_duration, raw_film_path

BACKUP_DIR = Path("data/backup")


@dataclass(frozen=True)
class Migration:
    db: Path
    backup: Path
    tables_checked: int
    added: int
    skipped: int


def table_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Row count of every table, by name."""
    names = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    return {name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in names}


def backup_path(db: Path, stamp: str, backup_dir: Path = BACKUP_DIR) -> Path:
    return backup_dir / f"{db.stem}_{stamp}{db.suffix}"


def make_verified_backup(db: Path, target: Path) -> int:
    """Copy db to target (sqlite3 backup API) and check every table's row count.

    Returns the number of tables checked. Raises if the target exists or any
    count differs.
    """
    assert not target.exists(), f"backup already exists: {target}"
    target.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(str(db))
    copy = sqlite3.connect(str(target))
    try:
        source.backup(copy)
        original, backed_up = table_row_counts(source), table_row_counts(copy)
    finally:
        copy.close()
        source.close()
    if original != backed_up:
        raise RuntimeError(f"backup of {db} differs: {original} vs {backed_up}")
    return len(original)


def add_durations(conn: sqlite3.Connection, durations: dict[str, float]) -> tuple[int, int]:
    """(added, skipped) after storing every duration in one transaction."""
    create_films_table(conn)
    added = skipped = 0
    conn.execute("BEGIN")
    try:
        for film_id in sorted(durations):
            if store_film_seconds(conn, film_id, durations[film_id]):
                added += 1
            else:
                skipped += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return added, skipped


def migrate(db: Path, durations: dict[str, float], stamp: str,
            backup_dir: Path = BACKUP_DIR) -> Migration:
    """Back up db, verify the backup, then add the durations."""
    if not db.exists():
        raise FileNotFoundError(f"index not found: {db}")
    target = backup_path(db, stamp, backup_dir)
    tables = make_verified_backup(db, target)
    conn = sqlite3.connect(str(db), isolation_level=None)
    try:
        added, skipped = add_durations(conn, durations)
    finally:
        conn.close()
    return Migration(db, target, tables, added, skipped)


def raw_durations(film_ids) -> dict[str, float]:
    """ingest.film_duration of each film's raw file: the value a build stores."""
    return {film_id: film_duration(raw_film_path(film_id)) for film_id in film_ids}


def format_report(migrations: list[Migration], durations: dict[str, float]) -> str:
    lines = [f"films: {len(durations)}",
             f"indexes[{len(migrations)}]{{db,backup,tables_checked,added,skipped}}:"]
    lines += [f"  {m.db.as_posix()},{m.backup.as_posix()},{m.tables_checked},{m.added},{m.skipped}"
              for m in migrations]
    lines.append(f"durations[{len(durations)}]{{film_id,duration_s}}:")
    lines += [f"  {film_id},{durations[film_id]}" for film_id in sorted(durations)]
    lines += ["help[2]:",
              "  Run `sceneit evaluate --split dev --seed 1234`",
              "  Restore with `cp <backup> <db>`, or `DROP TABLE films` on <db>"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, action="append", required=True,
                        help="index to migrate; repeat for several")
    args = parser.parse_args()
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    try:
        durations = raw_durations(INDEXED_FILMS)
        migrations = []
        for db in args.db:
            print(f"migrate: {db}", file=sys.stderr)
            migrations.append(migrate(db, durations, stamp))
    except (OSError, RuntimeError, AssertionError, DurationMismatchError,
            sqlite3.Error) as error:
        print(f"error: {error}")
        print("help[1]:\n  Check the --db paths; a failed migration leaves its backup in data/backup/")
        return 1
    print(format_report(migrations, durations), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
