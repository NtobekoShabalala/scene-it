"""SQLite video hash index with multi-index hashing and line-fit voting.

Each sampled frame of an indexed film is stored as its full-frame hash plus
one hash per portrait window (video_fingerprint.frame_hashes). Lookup follows
multi-index hashing (Norouzi, Punjani and Fleet, 2012): every 64-bit hash is
split into BAND_COUNT bands of BAND_BITS bits, each band is indexed on its
own, and a query probes every band value within BAND_RADIUS bits. By the
pigeonhole principle any stored hash within HAMMING_MAX bits of the query is
within BAND_RADIUS bits on at least one band, so no true neighbour is missed;
candidates are then filtered by their full Hamming distance.

Matching fits a line film_time = start + speed × query_time through the
matches (sceneit.voting), shared with the audio path. See docs/notes.md
(Video fingerprint, Line-fit voting).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from itertools import combinations
from pathlib import Path

import numpy as np

from sceneit import fusion_thresholds, media
from sceneit.index import NO_EXCLUSION, QueryResult
from sceneit.film_durations import FILMS_SCHEMA, film_seconds, store_film_seconds
from sceneit.ingest import film_duration
from sceneit.scenes import (MAX_PICTURE_LINES, FoundLine, SceneLine, best_film, main_line,
                            may_count, peel, scene_line, sum_by_film)
from sceneit.voting import (REFIT_RESIDUAL_S, LineVote, Matches, best_line, build_matches,
                            line_inside_film, near_line_mask)
from sceneit.video_fingerprint import (
    FULL_FRAME_WINDOW,
    HASH_BITS,
    frame_hashes,
    hamming,
    is_portrait,
)

# Default video index: built with WINDOW_STRIDE_PX = 4 (experiment 3).
# data/video_index.db is experiment 2's 5-window index, in the old schema.
VIDEO_DB_PATH = Path("data/video_index_stride4.db")

# Multi-index hashing: 4 bands × 16 bits = the 64-bit hash.
BAND_COUNT = 4
BAND_BITS = 16
BAND_MASK = (1 << BAND_BITS) - 1
assert BAND_COUNT * BAND_BITS == HASH_BITS

# Two frames match when their hashes differ in at most this many bits.
# Placeholder: to be tuned on split == dev only.
HAMMING_MAX = 10

# Per-band probe radius that keeps the no-miss guarantee (pigeonhole: some
# band differs by at most HAMMING_MAX // BAND_COUNT bits). Derived, not tuned.
BAND_RADIUS = HAMMING_MAX // BAND_COUNT

# Landscape video confidence threshold, set from dev noise by
# scripts/set_fusion_thresholds.py (experiment 6). Portrait queries are judged
# by other_films instead (sceneit.fusion).
VIDEO_CONFIDENCE_THRESHOLD = fusion_thresholds.LANDSCAPE_CONFIDENCE_THRESHOLD

# Frames buffered before each insert, so a film is never held in memory whole.
INSERT_BATCH_FRAMES = media.CHUNK_SECONDS * media.VIDEO_FPS

# SQLite integers are signed 64-bit; hashes are stored shifted into that range.
_SIGN_BIT = 1 << (HASH_BITS - 1)
_HASH_RANGE = 1 << HASH_BITS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS hashes (
    id        INTEGER PRIMARY KEY,
    film_id   TEXT    NOT NULL,
    frame_no  INTEGER NOT NULL,
    window_no INTEGER NOT NULL,
    hash      INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bands (
    is_window  INTEGER NOT NULL,
    band_no    INTEGER NOT NULL,
    band_value INTEGER NOT NULL,
    hash_id    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_band ON bands (is_window, band_no, band_value);
""" + FILMS_SCHEMA

# is_window in the bands table: 0 for a full-frame hash, 1 for a window hash.
# It leads the band index, so a landscape lookup never fetches window rows and
# a portrait lookup never fetches full-frame rows.
_FULL_FRAME_FLAG = 0
_WINDOW_FLAG = 1


@dataclass(frozen=True)
class BuildStats:
    """What indexing one film produced."""

    frames: int        # frames decoded at VIDEO_FPS
    hashes: int        # rows stored (full frames + windows)
    flat_frames: int   # frames whose full-frame image was flat and skipped


# ---------------------------------------------------------------------------
# Hash helpers
# ---------------------------------------------------------------------------


def to_signed(value: int) -> int:
    """Map an unsigned 64-bit hash into SQLite's signed integer range."""
    assert 0 <= value < _HASH_RANGE
    return value - _HASH_RANGE if value >= _SIGN_BIT else value


def to_unsigned(value: int) -> int:
    """Inverse of to_signed."""
    return value + _HASH_RANGE if value < 0 else value


def bands_of(value: int) -> list[int]:
    """Split a 64-bit hash into BAND_COUNT values; band 0 is the top bits."""
    return [
        (value >> (BAND_BITS * (BAND_COUNT - 1 - band_no))) & BAND_MASK
        for band_no in range(BAND_COUNT)
    ]


def band_neighbours(band_value: int, radius: int = BAND_RADIUS) -> list[int]:
    """Every BAND_BITS-bit value within `radius` bits of band_value, sorted."""
    neighbours = {band_value}
    for flips in range(1, radius + 1):
        for positions in combinations(range(BAND_BITS), flips):
            mask = 0
            for position in positions:
                mask |= 1 << position
            neighbours.add(band_value ^ mask)
    return sorted(neighbours)


def cluster_labels(hashes: list[int], max_distance: int = HAMMING_MAX) -> list[int]:
    """Cluster label per hash (single linkage, union-find); equal labels = one cluster."""
    parent = list(range(len(hashes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in combinations(range(len(hashes)), 2):
        if hamming(hashes[i], hashes[j]) <= max_distance:
            parent[root(i)] = root(j)
    return [root(i) for i in range(len(hashes))]


def cluster_count(hashes: list[int], max_distance: int = HAMMING_MAX) -> int:
    """Single-linkage clusters: hashes within max_distance are joined (union-find)."""
    return len(set(cluster_labels(hashes, max_distance)))


def match_order(distance: int, film_frame: int, window: int) -> tuple[int, int, int]:
    """Sort key of one query frame's matches: the best match is the smallest."""
    return distance, film_frame, window


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------


def open_video_db(
    db_path: Path | str = VIDEO_DB_PATH, *, create: bool = False
) -> sqlite3.Connection:
    """Open (and with create=True, initialise) the video index database."""
    db_path = Path(db_path)
    if not create and not db_path.exists():
        raise FileNotFoundError(
            f"Video index not found at {db_path}. "
            "Run scripts/build_video_index.py to build it."
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    if create:
        conn.executescript(_SCHEMA)
    _assert_current_schema(conn, db_path)
    return conn


def _assert_current_schema(conn: sqlite3.Connection, db_path: Path) -> None:
    """Fail loudly on an index built before bands had the is_window flag."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(bands)")}
    if "is_window" not in columns:
        conn.close()
        raise RuntimeError(
            f"{db_path} uses the old video index schema (no is_window flag). "
            "Rebuild it with scripts/build_video_index.py."
        )


def _insert_rows(
    conn: sqlite3.Connection, rows: list[tuple[str, int, int, int]]
) -> None:
    """Insert (film_id, frame_no, window_no, hash) rows and their bands."""
    if not rows:
        return
    (max_id,) = conn.execute("SELECT COALESCE(MAX(id), 0) FROM hashes").fetchone()
    hash_rows, band_rows = [], []
    for row_id, (film_id, frame_no, window_no, value) in enumerate(rows, max_id + 1):
        hash_rows.append((row_id, film_id, frame_no, window_no, to_signed(value)))
        is_window = _FULL_FRAME_FLAG if window_no == FULL_FRAME_WINDOW else _WINDOW_FLAG
        band_rows.extend(
            (is_window, band_no, band_value, row_id)
            for band_no, band_value in enumerate(bands_of(value))
        )
    conn.execute("BEGIN")
    conn.executemany("INSERT INTO hashes VALUES (?,?,?,?,?)", hash_rows)
    conn.executemany("INSERT INTO bands VALUES (?,?,?,?)", band_rows)
    conn.execute("COMMIT")


def build_film_video_index(
    conn: sqlite3.Connection, film_id: str, path: Path | str
) -> BuildStats:
    """Stream one film's frames, hash each frame and its windows, store them.

    The film's duration (ffprobe) is stored in the films table first (step F3a).
    """
    store_film_seconds(conn, film_id, film_duration(path))
    frames = stored = flat_frames = 0
    batch: list[tuple[str, int, int, int]] = []
    for frame_no, frame in enumerate(media.video_frames(path)):
        frames += 1
        hashes = frame_hashes(frame, with_windows=True)
        if all(window_no != FULL_FRAME_WINDOW for window_no, _ in hashes):
            flat_frames += 1
        batch.extend((film_id, frame_no, w, h) for w, h in hashes)
        if frames % INSERT_BATCH_FRAMES == 0:
            _insert_rows(conn, batch)
            stored += len(batch)
            batch = []
    _insert_rows(conn, batch)
    stored += len(batch)
    return BuildStats(frames=frames, hashes=stored, flat_frames=flat_frames)


# ---------------------------------------------------------------------------
# Query
# ---------------------------------------------------------------------------


def _lookup_sql(probe_count: int) -> str:
    """Band lookup for one band; the window flag is filtered inside idx_band."""
    placeholders = ",".join("?" * probe_count)
    return (
        "SELECT h.id, h.film_id, h.frame_no, h.window_no, h.hash FROM bands b "
        "JOIN hashes h ON h.id = b.hash_id "
        f"WHERE b.is_window = ? AND b.band_no = ? AND b.band_value IN ({placeholders})"
    )


def neighbour_hashes(
    conn: sqlite3.Connection, query_hash: int, portrait: bool
) -> dict[tuple[str, int, int], tuple[int, int]]:
    """(film_id, frame_no, window_no) -> (Hamming distance, unsigned stored hash)
    of every stored hash within HAMMING_MAX of query_hash.

    A portrait query is compared with window hashes only, a landscape query
    with full-frame hashes only (window_no FULL_FRAME_WINDOW).
    """
    is_window = _WINDOW_FLAG if portrait else _FULL_FRAME_FLAG
    matches: dict[tuple[str, int, int], tuple[int, int]] = {}
    seen_ids: set[int] = set()
    for band_no, band_value in enumerate(bands_of(query_hash)):
        probes = band_neighbours(band_value)
        rows = conn.execute(
            _lookup_sql(len(probes)), (is_window, band_no, *probes)
        ).fetchall()
        for row_id, film_id, frame_no, window_no, stored in rows:
            if row_id in seen_ids:
                continue
            seen_ids.add(row_id)
            unsigned = to_unsigned(stored)
            distance = hamming(query_hash, unsigned)
            if distance <= HAMMING_MAX:
                matches[(film_id, frame_no, window_no)] = (distance, unsigned)
    return matches


def find_neighbour_windows(
    conn: sqlite3.Connection, query_hash: int, portrait: bool
) -> set[tuple[str, int, int]]:
    """(film_id, frame_no, window_no) of stored hashes within HAMMING_MAX of query_hash."""
    return set(neighbour_hashes(conn, query_hash, portrait))


def find_neighbours(
    conn: sqlite3.Connection, query_hash: int, portrait: bool
) -> set[tuple[str, int]]:
    """(film_id, frame_no) of stored hashes within HAMMING_MAX of query_hash."""
    return {(film, frame) for film, frame, _ in find_neighbour_windows(conn, query_hash, portrait)}


@dataclass(frozen=True)
class BestWindow:
    """The window through which one match is closest to its query frame."""

    distance: int   # Hamming
    window: int
    stored: int     # the window's unsigned stored hash


@dataclass(frozen=True)
class VideoLookup:
    """A clip's index hits: one match per (query frame, film, film frame).

    windows[i] holds the sorted window numbers through which match i was
    found (one or more adjacent windows can match the same film frame);
    best[i] is the closest of them (match_order).
    """

    matches: Matches
    windows: tuple[tuple[int, ...], ...]
    best: tuple[BestWindow, ...]
    hashable: int  # query frames with a (non-flat) hash
    frames: int = 0  # every decoded query frame, hashable or not (clip duration)
    portrait: bool = False  # looked up as windows (find_neighbours)

    def __post_init__(self) -> None:
        assert len(self.windows) == len(self.best) == len(self.matches)


def _best_window(film_frame: int, found: dict[int, tuple[int, int]]) -> BestWindow:
    """The best of one film frame's windows: found is window -> (distance, stored)."""
    window = min(found, key=lambda w: match_order(found[w][0], film_frame, w))
    distance, stored = found[window]
    return BestWindow(distance, window, stored)


def video_lookup(conn: sqlite3.Connection, clip_path: Path | str,
                 exclude_films: frozenset[str] = NO_EXCLUSION) -> VideoLookup:
    """Hash every sampled frame of the clip and look each up.

    Neighbours from exclude_films are dropped (treated as not indexed).
    """
    films, query_times, film_times, voters, windows, best = [], [], [], [], [], []
    hashable = frames = 0
    portrait = False
    for query_frame_no, frame in enumerate(media.video_frames(clip_path)):
        frames += 1
        portrait = is_portrait(frame)
        hashes = frame_hashes(frame, with_windows=False)
        if not hashes:
            continue
        hashable += 1
        (_, query_hash), = hashes
        by_frame: dict[tuple[str, int], dict[int, tuple[int, int]]] = {}
        for (film_id, frame_no, window_no), found in neighbour_hashes(
                conn, query_hash, portrait).items():
            if film_id not in exclude_films:
                by_frame.setdefault((film_id, frame_no), {})[window_no] = found
        for film_id, frame_no in sorted(by_frame):
            films.append(film_id)
            query_times.append(query_frame_no / media.VIDEO_FPS)
            film_times.append(frame_no / media.VIDEO_FPS)
            voters.append(query_frame_no)
            windows.append(tuple(sorted(by_frame[(film_id, frame_no)])))
            best.append(_best_window(frame_no, by_frame[(film_id, frame_no)]))
    return VideoLookup(build_matches(films, query_times, film_times, voters),
                       tuple(windows), tuple(best), hashable, frames, portrait)


def other_film_counts(matches: Matches, film_id: str, voters: np.ndarray) -> tuple[int, ...]:
    """Per voter, in the order given: its matches in films other than film_id."""
    elsewhere = matches.voter_id[matches.film_index != matches.film_ids.index(film_id)]
    return tuple(int((elsewhere == voter).sum()) for voter in voters)


def other_film_matches(matches: Matches, line: LineVote) -> tuple[int, ...]:
    """Per voting frame (in frame order): its matches in films other than line's.

    Voting frames are query frames with a match of line's film within
    REFIT_RESIDUAL_S of the line. Matches inside line's own film cost
    nothing (a film may repeat itself); see docs/notes.md (Fusion).
    """
    voting = np.unique(matches.voter_id[near_line_mask(matches, line, REFIT_RESIDUAL_S)])
    return other_film_counts(matches, line.film_id, voting)


def _other_films_weight(counts: tuple[int, ...]) -> float:
    """The portrait evidence of voting frames: 1 for a frame that matches no other
    film, less the more other films' frames it matches (other_film_counts)."""
    return sum(1.0 / (1 + n) for n in counts)


def landed_hashes(lookup: VideoLookup, rows: np.ndarray) -> dict[int, int]:
    """Voting frame -> stored hash of its best match (match_order) among rows, the
    row numbers of the matches on a line."""
    matches = lookup.matches
    landed: dict[int, tuple[tuple[int, int, int], int]] = {}   # voter -> (order, hash)
    for i in rows:
        film_frame = round(float(matches.film_time_s[i]) * media.VIDEO_FPS)
        best = lookup.best[i]
        found = (match_order(best.distance, film_frame, best.window), best.stored)
        voter = int(matches.voter_id[i])
        landed[voter] = min(found, landed.get(voter, found))
    return {voter: stored for voter, (_, stored) in landed.items()}


def count_film_images(lookup: VideoLookup, line: LineVote) -> int:
    """Distinct film images the voting frames land on (docs/notes.md, Fusion).

    Each voting frame (as in other_film_matches) lands on its best match on
    the line. The stored hashes landed on are joined by single linkage at
    HAMMING_MAX; the count is the number of clusters. One still picture
    matched over and over counts 1.
    """
    rows = np.flatnonzero(near_line_mask(lookup.matches, line, REFIT_RESIDUAL_S))
    return cluster_count(list(landed_hashes(lookup, rows).values()))


def query_video_index(
    conn: sqlite3.Connection, clip_path: Path | str,
    exclude_films: frozenset[str] = NO_EXCLUSION,
) -> QueryResult | None:
    """Best-candidate video match for a clip, with all its lines; None if no frame
    is hashable. See result_with_scenes. exclude_films: films treated as not indexed.
    """
    return result_with_scenes(conn, video_lookup(conn, clip_path, exclude_films))


def result_from_lookup(conn: sqlite3.Connection, lookup: VideoLookup) -> QueryResult | None:
    """The answer from one line, the best one; None if no frame is hashable.

    How landscape clips are answered, and portrait ones before task MS-2.
    """
    return None if lookup.hashable == 0 else _line_result(conn, lookup, best_line(lookup.matches))


def _line_result(conn: sqlite3.Connection, lookup: VideoLookup,
                 line: LineVote | None) -> QueryResult:
    """The result of one line. start_s and speed come from the line fit
    (sceneit.voting); confidence = distinct query frames voting for the line's bin
    pair ÷ hashable query frames. The film's duration for line validity comes from
    conn's films table."""
    if line is None:
        return QueryResult(film_id=None, start_s=0.0, confidence=0.0)
    hashable = lookup.hashable
    confidence = line.votes / hashable
    assert 0.0 < confidence <= 1.0, confidence
    other = other_film_matches(lookup.matches, line)
    clip_s = lookup.frames / media.VIDEO_FPS
    return QueryResult(
        line_valid=line_inside_film(line.start_s, line.speed, clip_s,
                                    film_seconds(conn, line.film_id)),
        other_films=_other_films_weight(other) / hashable,
        other_frames=other,
        film_images=count_film_images(lookup, line),
        film_id=line.film_id,
        start_s=line.start_s,
        confidence=confidence,
        speed=line.speed,
        fit=line.fit,
        refits=line.refits,
    )


# ---------------------------------------------------------------------------
# All the clip's lines (task MS-2)
# ---------------------------------------------------------------------------


def result_with_scenes(conn: sqlite3.Connection, lookup: VideoLookup) -> QueryResult | None:
    """The clip's answer and all its lines; None if no frame is hashable.

    Portrait: the film whose lines hold the most evidence together. Landscape: the
    best line alone (result_from_lookup); its other lines only show an edit
    (scenes.picture_shows_edit).
    """
    if lookup.hashable == 0:
        return None
    peeled = peel(lookup.matches, MAX_PICTURE_LINES)
    counted = _counted_lines(conn, lookup, peeled)
    if lookup.portrait:
        return _added_up_result(lookup, counted)
    # No line of two frames: the single best frame, as result_from_lookup gives it.
    line = peeled[0].line if peeled else best_line(lookup.matches)
    return replace(_line_result(conn, lookup, line), lines=tuple(x for _, x in counted))


def _counted_lines(conn: sqlite3.Connection, lookup: VideoLookup,
                   peeled: list[FoundLine]) -> list[tuple[FoundLine, SceneLine]]:
    """The lines that may add evidence (scenes.may_count), each with its evidence."""
    matches, counted = lookup.matches, []
    for found in peeled:
        film = found.line.film_id
        if may_count(matches, found, film_seconds(conn, film)):
            weight = (_other_films_weight(other_film_counts(matches, film, found.voters))
                      if lookup.portrait else len(found.voters))
            counted.append((found, scene_line(matches, found, weight / lookup.hashable,
                                              found.rows)))
    return counted


def _added_up_result(lookup: VideoLookup,
                     counted: list[tuple[FoundLine, SceneLine]]) -> QueryResult:
    """The film with the most evidence over all its lines. Its start and speed are
    its main line's; its images are counted over the frames of all its lines. Every
    line counted lies inside the film, so line_valid is True."""
    lines = tuple(x for _, x in counted)
    scores = sum_by_film(lines)
    film = best_film(scores)
    if film is None:
        return QueryResult(film_id=None, start_s=0.0, confidence=0.0)
    own = [(found, x) for found, x in counted if x.film == film]
    main = main_line(x for _, x in own)
    line, = (found.line for found, x in own if x is main)
    landed: dict[int, int] = {}
    for found, _ in own:
        landed.update(landed_hashes(lookup, found.rows))
    return QueryResult(
        film_id=film, start_s=line.start_s, confidence=line.votes / lookup.hashable,
        speed=line.speed, fit=line.fit, refits=line.refits, line_valid=True,
        other_films=scores[film],
        other_frames=tuple(n for found, _ in own
                           for n in other_film_counts(lookup.matches, film, found.voters)),
        film_images=cluster_count(list(landed.values())), lines=lines)
