"""SQLite-backed audio hash index.

Schema: one row per (hash, film, anchor_time).  Querying a clip extracts its
hashes, looks up each in the table, and votes on the most coherent
(film_id, time_offset) pair.

The database lives at DB_PATH by convention; callers may override via
open_db(path).  build_film_index and query_index are the two operations the
pipeline uses.
"""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sceneit.fingerprint import (
    FFT_HOP_SAMPLES,
    hashes_for_audio,
)
from sceneit.media import SAMPLE_RATE_HZ

# Default location for the audio hash database.
DB_PATH = Path("data/audio_index.db")

# Placeholder threshold.  The correct value will be read from split=dev recall
# results during the evaluate step and recorded in docs/experiments.md.  Do
# not set this from intuition; set it from data.
CONFIDENCE_THRESHOLD = 0.005

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hashes (
    hash     INTEGER NOT NULL,
    film_id  TEXT    NOT NULL,
    t_anchor INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hash ON hashes (hash);
"""


@dataclass
class QueryResult:
    """Best-candidate result from query_index.

    Always returned when query hashes exist; the caller decides whether the
    confidence is high enough to call it a match.

    film_id is None when no DB rows matched any query hash at all (empty
    histogram).  confidence is 0.0 in that case.
    """
    film_id: str | None   # None → no DB hits; still returned so CLI can report confidence
    start_s: float        # 0.0 when film_id is None
    confidence: float     # coherent_hits / total_query_hashes; 0.0 when no DB hits
    audio_hit: bool = field(default=True)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def open_db(db_path: Path | str = DB_PATH, *, create: bool = False) -> sqlite3.Connection:
    """Open (and optionally create) the SQLite database at db_path.

    create=True  — create the file and schema if it does not exist.
    create=False — raise FileNotFoundError if the file does not exist.

    Returns a connection with isolation_level=None so callers control
    transactions explicitly with BEGIN / COMMIT.
    """
    db_path = Path(db_path)
    if not create and not db_path.exists():
        raise FileNotFoundError(
            f"Audio index not found at {db_path}. "
            "Run scripts/build_index.py to build it."
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")  # safe concurrent reads
    if create:
        conn.executescript(_SCHEMA)
    return conn


# ---------------------------------------------------------------------------
# Index build
# ---------------------------------------------------------------------------


def build_film_index(
    conn: sqlite3.Connection,
    film_id: str,
    path: Path | str,
) -> int:
    """Fingerprint one film and insert all hashes into the open connection.

    Returns the number of hashes inserted.  Prints a warning to stderr and
    returns 0 if the film has no audio (e.g. the_immigrant).

    All inserts happen in a single transaction for speed.
    """
    hashes = hashes_for_audio(path)
    if not hashes:
        print(
            f"warning: {film_id} has no audio — skipping (audio recall will be n=0)",
            file=sys.stderr,
        )
        return 0

    rows = [(h, film_id, t) for h, t in hashes]
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO hashes(hash, film_id, t_anchor) VALUES (?,?,?)", rows)
    conn.execute("COMMIT")
    return len(rows)


# ---------------------------------------------------------------------------
# Query
# ---------------------------------------------------------------------------


def query_index(
    conn: sqlite3.Connection,
    clip_path: Path | str,
) -> QueryResult | None:
    """Return the best-candidate match for a query clip, or None if the clip
    has no audio / produces no hashes.

    The returned QueryResult always carries the best (film_id, start_s,
    confidence) found — even when confidence is below any threshold.  The
    caller is responsible for deciding whether the confidence constitutes a
    match (see CONFIDENCE_THRESHOLD).

    Returns None only when the clip yields no fingerprint hashes at all
    (e.g. the clip has no audio stream).

    confidence = coherent_hit_count / total_query_hashes

    start_s is recovered from the winning time offset:
        offset_frames = t_index_anchor - t_query_anchor
        start_s = offset_frames * FFT_HOP_SAMPLES / SAMPLE_RATE_HZ
    """
    query_hashes = hashes_for_audio(clip_path)
    if not query_hashes:
        return None

    total = len(query_hashes)

    # Build histogram: (film_id, offset) → count.
    # offset = t_index_anchor − t_query_anchor (in hop units).
    histogram: dict[tuple[str, int], int] = {}
    for hash_val, t_query in query_hashes:
        rows = conn.execute(
            "SELECT film_id, t_anchor FROM hashes WHERE hash = ?",
            (hash_val,),
        ).fetchall()
        for film_id, t_index in rows:
            key = (film_id, t_index - t_query)
            histogram[key] = histogram.get(key, 0) + 1

    if not histogram:
        # Query hashes exist but none appeared in the index at all.
        return QueryResult(film_id=None, start_s=0.0, confidence=0.0)

    # Find the winning (film_id, offset) bin.
    best_key, best_count = max(histogram.items(), key=lambda kv: kv[1])
    best_film_id, best_offset = best_key
    confidence = best_count / total
    start_s = best_offset * FFT_HOP_SAMPLES / SAMPLE_RATE_HZ

    return QueryResult(
        film_id=best_film_id,
        start_s=start_s,
        confidence=confidence,
    )
