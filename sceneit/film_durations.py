"""Film durations stored inside each index (step F3a).

Line validity (voting.line_inside_film) needs each matched film's length. It
is written into the index at build time (ingest.film_duration, an ffprobe of
the raw film), so a query never needs data/raw/. The audio and the video
index each keep their own films table, written and read by these functions.
Existing indexes get the table from scripts/add_film_durations.py.
"""
from __future__ import annotations

import sqlite3

FILMS_SCHEMA = """
CREATE TABLE IF NOT EXISTS films (
    film_id    TEXT PRIMARY KEY,
    duration_s REAL NOT NULL
);
"""

MIGRATION_HINT = "run scripts/add_film_durations.py --db <index> to add film durations"


class MissingDurationError(LookupError):
    """The index has no stored duration for a film it returned."""


class DurationMismatchError(ValueError):
    """A film's duration is already stored with a different value."""


def create_films_table(conn: sqlite3.Connection) -> None:
    conn.executescript(FILMS_SCHEMA)


def stored_film_seconds(conn: sqlite3.Connection, film_id: str) -> float | None:
    """The stored duration of film_id; None when the row or the table is missing."""
    try:
        row = conn.execute("SELECT duration_s FROM films WHERE film_id = ?",
                           (film_id,)).fetchone()
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            return None
        raise
    return None if row is None else float(row[0])


def store_film_seconds(conn: sqlite3.Connection, film_id: str, seconds: float) -> bool:
    """Store film_id's duration. True if written, False if already stored equal.

    Raises DurationMismatchError if a different value is already stored.
    """
    assert seconds > 0, (film_id, seconds)
    stored = stored_film_seconds(conn, film_id)
    if stored is not None:
        if stored != seconds:
            raise DurationMismatchError(
                f"{film_id}: stored duration {stored} s, new value {seconds} s")
        return False
    conn.execute("INSERT INTO films(film_id, duration_s) VALUES (?, ?)", (film_id, seconds))
    return True


def all_film_seconds(conn: sqlite3.Connection) -> dict[str, float]:
    """Every stored duration, {film_id: seconds}, in film_id order.

    Raises MissingDurationError if the index has no films table.
    """
    try:
        rows = conn.execute("SELECT film_id, duration_s FROM films ORDER BY film_id").fetchall()
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            raise MissingDurationError(f"index has no films table; {MIGRATION_HINT}") from error
        raise
    return {film_id: float(seconds) for film_id, seconds in rows}


def film_seconds(conn: sqlite3.Connection, film_id: str) -> float:
    """The stored duration of film_id. Raises MissingDurationError if absent."""
    seconds = stored_film_seconds(conn, film_id)
    if seconds is None:
        raise MissingDurationError(f"no duration stored for {film_id!r}; {MIGRATION_HINT}")
    return seconds
