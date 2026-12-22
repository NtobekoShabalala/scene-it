"""SQLite-backed audio hash index.

Schema: one row per (hash, film, anchor_time).  Querying a clip extracts its
hashes, looks up each in the table, and votes on the most coherent
(film_id, time_offset) pair.

The database lives at DB_PATH by convention; callers may override via
open_db(path).  build_film_index and query_step_a are the two operations the
pipeline uses.
"""

from __future__ import annotations

import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from sceneit.fingerprint import (
    FFT_HOP_SAMPLES,
    ClipAudio,
    clip_hashes,
    decode_clip_audio,
    hashes_for_audio,
)
from sceneit import fusion_thresholds
from sceneit.scenes import SceneLine, SoundSearch
from sceneit.film_durations import FILMS_SCHEMA, store_film_seconds
from sceneit.ingest import film_duration
from sceneit.media import SAMPLE_RATE_HZ
from sceneit.voting import FIT_NONE, Matches, best_line, build_matches, count_tight_inliers

# Seconds per audio hop: anchor times are stored in hops.
HOP_S = FFT_HOP_SAMPLES / SAMPLE_RATE_HZ

# A tight inlier lies within one hop of the fitted line: the time resolution
# of the anchors themselves. Audio confidence counts tight inliers (exp 4c),
# because the 0.4 s pair window collects random hits.
TIGHT_INLIER_TOLERANCE_S = HOP_S

# Default location for the audio hash database.
DB_PATH = Path("data/audio_index.db")

# Audio confidence threshold, set from dev noise by
# scripts/set_fusion_thresholds.py (experiment 6); one source of truth.
CONFIDENCE_THRESHOLD = fusion_thresholds.AUDIO_CONFIDENCE_THRESHOLD

# No film excluded: the normal query. Step F0's runner-up passes exclude the
# winning (or true) film to see the best result without it.
NO_EXCLUSION: frozenset[str] = frozenset()

# Most hash values per batched lookup SELECT: 999 is SQLite's oldest default
# limit on bound variables, so it works on any SQLite build. Not tuned.
LOOKUP_BATCH = 999

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hashes (
    hash     INTEGER NOT NULL,
    film_id  TEXT    NOT NULL,
    t_anchor INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hash ON hashes (hash);
""" + FILMS_SCHEMA


@dataclass(frozen=True)
class ConfirmInfo:
    """How the audio query (sceneit.audio_query, step B1b) chose its result.

    route: "A" (step A won), "B" (a confirmed speed candidate won) or
    "cascade" (step A cleared the audio threshold, so step B never ran; F3c).
    a_*: step A's pass. b_*: the best confirmed candidate (after any
    refine), None when nothing was confirmed. unrefined_*: that candidate
    before the refine, set only when the refine ran.
    """

    route: str
    search_rank: int | None       # search rank of the B winner; None when A won
    refine: str                   # "none", "ran" (not kept) or "kept"
    a_confidence: float
    a_tight_inliers: int
    a_query_hashes: int
    b_film: str | None = None
    b_start_s: float | None = None
    b_speed: float | None = None
    b_confidence: float | None = None
    b_tight_inliers: int | None = None
    b_query_hashes: int | None = None
    unrefined_start_s: float | None = None
    unrefined_speed: float | None = None
    unrefined_confidence: float | None = None


@dataclass
class QueryResult:
    """Best-candidate result from an audio query (step A or sceneit.audio_query).

    Always returned when query hashes exist; the caller decides whether the
    confidence is high enough to call it a match.

    film_id is None when no DB rows matched any query hash at all (empty
    histogram).  confidence is 0.0 in that case.
    """
    film_id: str | None   # None → no DB hits; still returned so CLI can report confidence
    start_s: float        # 0.0 when film_id is None
    confidence: float     # audio: tight inliers / query hashes; 0.0 when no DB hits
    speed: float = 1.0    # fitted clip speed; 1.0 when film_id is None
    fit: str = FIT_NONE   # how the line was obtained (sceneit.voting.FIT_*)
    refits: int = 0       # refits whose match set changed (sceneit.voting.MAX_REFITS cap)
    tight_inliers: int | None = None  # audio: hashes within one hop of the line
    query_hashes: int | None = None   # audio: hashes extracted from the clip
    pair_votes: int | None = None     # audio: distinct hashes in the winning bin pair
    confirm: ConfirmInfo | None = None  # audio: set by sceneit.audio_query (step B1b)
    line_valid: bool | None = None    # the line keeps the clip inside the film; None without a film
    other_films: float | None = None  # video: Σ 1/(1 + other-film matches) over voting frames ÷ hashable
    other_frames: tuple[int, ...] | None = None  # video: other-film matches per voting frame
    film_images: int | None = None    # video: distinct film images the votes land on
    lines: tuple[SceneLine, ...] = ()  # video: every line that may count (sceneit.scenes)
    # audio: this result's own matches, kept so that more lines can be looked for.
    search: SoundSearch | None = field(default=None, compare=False, repr=False)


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

    The film's duration (ffprobe) is stored in the films table first, even
    without audio, so line validity never needs the raw film (step F3a).

    All inserts happen in a single transaction for speed.
    """
    store_film_seconds(conn, film_id, film_duration(path))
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


def _lookup_matches(conn: sqlite3.Connection, query_hashes: list[tuple[int, int]],
                    exclude_films: frozenset[str] = NO_EXCLUSION) -> Matches:
    """Every index row sharing a query hash, in seconds; voter = hash number.

    Each distinct hash is looked up once (lookup_hash_rows, batched); a hash
    value that occurs at several anchors still gets its rows once per
    occurrence, each with its own voter. Rows of exclude_films are dropped.
    """
    values = np.array([h for h, _ in query_hashes], dtype=np.int64)
    anchors = np.array([t for _, t in query_hashes], dtype=np.int64)
    rows = without_films(lookup_hash_rows(conn, values), exclude_films)
    return join_rows(values, anchors, rows, 1.0)


@dataclass(frozen=True)
class HashRows:
    """Index rows as columns, sorted by (hash, film_id, t_anchor)."""

    hash: np.ndarray      # int64
    film_id: np.ndarray   # str
    t_anchor: np.ndarray  # int64, in hops

    def __post_init__(self) -> None:
        assert len(self.hash) == len(self.film_id) == len(self.t_anchor)

    def __len__(self) -> int:
        return len(self.hash)


def lookup_hash_rows(conn: sqlite3.Connection, hash_values,
                     batch_size: int = LOOKUP_BATCH) -> HashRows:
    """Every index row whose hash is one of hash_values, each distinct hash
    looked up once.

    Batched as WHERE hash IN (…) with at most batch_size values per SELECT;
    batch_size = 1 is the per-hash SELECT. Rows are sorted, so the result
    never depends on SQLite's row order or on the batch size.
    """
    assert batch_size >= 1, batch_size
    distinct = np.unique(np.asarray(hash_values, dtype=np.int64)).tolist()
    rows: list[tuple[int, str, int]] = []
    for begin in range(0, len(distinct), batch_size):
        chunk = distinct[begin:begin + batch_size]
        placeholders = ",".join("?" * len(chunk))
        rows += conn.execute(
            f"SELECT hash, film_id, t_anchor FROM hashes WHERE hash IN ({placeholders})",
            chunk,
        ).fetchall()
    rows.sort()
    return HashRows(
        hash=np.array([r[0] for r in rows], dtype=np.int64),
        film_id=np.array([r[1] for r in rows], dtype=str),
        t_anchor=np.array([r[2] for r in rows], dtype=np.int64),
    )


def without_films(rows: HashRows, films: frozenset[str]) -> HashRows:
    """rows without those of films, order kept. No films: rows itself, unchanged."""
    if not films:
        return rows
    keep = ~np.isin(rows.film_id, sorted(films))
    return HashRows(hash=rows.hash[keep], film_id=rows.film_id[keep],
                    t_anchor=rows.t_anchor[keep])


def join_rows(values: np.ndarray, anchor_frames: np.ndarray, rows: HashRows,
              time_divisor: float) -> Matches:
    """Query hashes joined with looked-up rows into Matches.

    Entry i (values[i] at anchor_frames[i]) gets a copy of every row with
    hash values[i], with voter id i, so repeated values vote separately.
    Query time = anchor frame × HOP_S / time_divisor: 1.0 for step A, s for
    hashes rescaled by s (sceneit.speed_search). rows must be sorted by hash.
    """
    values = np.asarray(values, dtype=np.int64)
    anchor_frames = np.asarray(anchor_frames, dtype=np.int64)
    assert values.shape == anchor_frames.shape, (values.shape, anchor_frames.shape)
    starts = np.searchsorted(rows.hash, values, side="left")
    counts = np.searchsorted(rows.hash, values, side="right") - starts
    entry = np.repeat(np.arange(len(values), dtype=np.int64), counts)
    before = np.cumsum(counts) - counts
    row = np.repeat(starts - before, counts) + np.arange(int(counts.sum()), dtype=np.int64)
    return build_matches(
        rows.film_id[row],
        anchor_frames[entry] * HOP_S / time_divisor,
        rows.t_anchor[row] * HOP_S,
        entry,
    )


def query_step_a(
    conn: sqlite3.Connection,
    clip_path: Path | str,
) -> QueryResult | None:
    """Step A on a clip file: decode once (decode_clip_audio), then
    query_decoded. None when the clip has no audio or no hashes."""
    audio = decode_clip_audio(clip_path)
    if audio is None:
        return None
    return query_decoded(conn, audio)


def query_decoded(conn: sqlite3.Connection, audio: ClipAudio,
                  exclude_films: frozenset[str] = NO_EXCLUSION) -> QueryResult | None:
    """Step A on an already decoded clip (fingerprint.clip_hashes)."""
    return query_hashes_result(conn, clip_hashes(audio), exclude_films=exclude_films)


def query_hashes_result(
    conn: sqlite3.Connection,
    query_hashes: list[tuple[int, int]],
    exclude_films: frozenset[str] = NO_EXCLUSION,
) -> QueryResult | None:
    """Return the best-candidate match for a clip's hashes, or None if there
    are no hashes.

    The returned QueryResult always carries the best (film_id, start_s,
    confidence) found — even when confidence is below any threshold.  The
    caller is responsible for deciding whether the confidence constitutes a
    match (see CONFIDENCE_THRESHOLD).

    Returns None only when the clip yields no fingerprint hashes at all
    (e.g. the clip has no audio stream).

    confidence = tight inliers / total_query_hashes: distinct query hashes
    with a match within TIGHT_INLIER_TOLERANCE_S of the fitted line. The
    winner itself is still chosen by winning-pair votes (pair_votes).

    The vote is a line fit (sceneit.voting): film time = start + speed ×
    clip time, so start_s and speed come from the winning line.

    exclude_films: films treated as not indexed (their rows are dropped).
    """
    if not query_hashes:
        return None
    total = len(query_hashes)

    matches = _lookup_matches(conn, query_hashes, exclude_films)
    line = best_line(matches)
    if line is None:
        # Query hashes exist but none appeared in the index at all.
        return QueryResult(
            film_id=None, start_s=0.0, confidence=0.0,
            tight_inliers=0, query_hashes=total, pair_votes=0,
        )
    tight_inliers = count_tight_inliers(matches, line, TIGHT_INLIER_TOLERANCE_S)
    confidence = tight_inliers / total
    # 0 is possible: a fallback line (grid speed, bin offset) can miss every hash.
    assert 0.0 <= confidence <= 1.0, confidence
    return QueryResult(
        film_id=line.film_id,
        start_s=line.start_s,
        confidence=confidence,
        speed=line.speed,
        fit=line.fit,
        refits=line.refits,
        tight_inliers=tight_inliers,
        query_hashes=total,
        pair_votes=line.votes,
        search=SoundSearch(matches, line, total, TIGHT_INLIER_TOLERANCE_S),
    )
