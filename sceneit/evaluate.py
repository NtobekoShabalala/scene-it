"""Evaluate the matcher on one manifest split.

Runs query_index on every manifest row of a split, keeps one QueryRecord per
query, and turns the records into the metric tables AGENTS.md asks for:
recall per path, wrong-film and false-accept rates, start-time error, index
size and query latency. Every proportion carries n and a Wilson 95% interval.

Audio and video are reported as separate paths; fused prints n/a until the
fusion rule exists.
"""

from __future__ import annotations

import csv
import math
import statistics
import sys
import time
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Callable, Iterable

from sceneit import fusion, media
from sceneit.distort import SPEED_FACTOR
from sceneit.audio_query import query_index
from sceneit.index import ConfirmInfo
from sceneit.ingest import raw_film_path
from sceneit.video_index import query_video_index
from sceneit.voting import FIT_REJECTED, MAX_REFITS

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

REPORTS_DIR = Path("reports")

# The two matching paths, in report order.
AUDIO = "audio"
VIDEO = "video"
PATHS = (AUDIO, VIDEO)

# The fused answer (sceneit.fusion), reported as a third path from experiment 6.
FUSED = "fused"
REPORT_PATHS = (AUDIO, VIDEO, FUSED)

# Per-path fields of each query, in CSV order (prefixed with the path name).
PATH_CSV_FIELDS = ("film", "start_s", "speed", "fit", "refits", "confidence", "latency_ms")

# Audio-only fields, after the per-path ones: raw counts for threshold work.
AUDIO_EXTRA_CSV_COLUMNS = ("audio_tight_inliers", "audio_query_hashes", "audio_pair_votes")

# Audio step-B1b fields (index.ConfirmInfo), after the extras: how the audio
# query chose between step A and the confirmed speed candidates.
# (field, parse, format)
CONFIRM_FIELDS = (
    ("route", str, ""), ("search_rank", int, ""), ("refine", str, ""),
    ("a_confidence", float, ".6f"), ("a_tight_inliers", int, ""), ("a_query_hashes", int, ""),
    ("b_film", str, ""), ("b_start_s", float, ".3f"), ("b_speed", float, ".5f"),
    ("b_confidence", float, ".6f"), ("b_tight_inliers", int, ""), ("b_query_hashes", int, ""),
    ("unrefined_start_s", float, ".3f"), ("unrefined_speed", float, ".5f"),
    ("unrefined_confidence", float, ".6f"),
)
CONFIRM_CSV_COLUMNS = tuple(f"audio_{name}" for name, _, _ in CONFIRM_FIELDS)
assert tuple(name for name, _, _ in CONFIRM_FIELDS) == tuple(f.name for f in fields(ConfirmInfo))

_CLIP_CSV_COLUMNS = ("path", "film_id", "true_start", "distortion_type", "in_catalogue")


def _path_columns(fields: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(f"{path}_{field}" for path in PATHS for field in fields)


# Fusion inputs (step F1), last: each path's line validity and, for video,
# the other_films score (sceneit.video_index.other_film_matches).
FUSION_INPUT_CSV_COLUMNS = ("audio_line_valid", "video_line_valid", "video_other_films")

# Experiment 5 up to step F1: no fusion-input columns.
EXP5_QUERY_CSV_COLUMNS = (
    _CLIP_CSV_COLUMNS + ("portrait",) + _path_columns(PATH_CSV_FIELDS) + AUDIO_EXTRA_CSV_COLUMNS
    + CONFIRM_CSV_COLUMNS
)

# One row per query in reports/<date>_<HHMM>_<split>_queries.csv.
QUERY_CSV_COLUMNS = EXP5_QUERY_CSV_COLUMNS + FUSION_INPUT_CSV_COLUMNS

# Older layouts read_queries_csv still accepts: experiment 4b (no pair
# votes; audio confidence was pair votes / hashes), experiment 4 (no refits),
# experiment 3 and the performance run (no speed, fit or audio counts), and
# experiment 2 (also no portrait column). Missing fields are read as None,
# never as a default. Experiment 4c up to B1b-prep: no step-B1b columns.
EXP4C_QUERY_CSV_COLUMNS = (
    _CLIP_CSV_COLUMNS + ("portrait",) + _path_columns(PATH_CSV_FIELDS) + AUDIO_EXTRA_CSV_COLUMNS
)
_EXP4_AUDIO_EXTRA = ("audio_tight_inliers", "audio_query_hashes")
EXP4B_QUERY_CSV_COLUMNS = (
    _CLIP_CSV_COLUMNS + ("portrait",) + _path_columns(PATH_CSV_FIELDS) + _EXP4_AUDIO_EXTRA
)
_EXP4_PATH_FIELDS = ("film", "start_s", "speed", "fit", "confidence", "latency_ms")
EXP4_QUERY_CSV_COLUMNS = (
    _CLIP_CSV_COLUMNS + ("portrait",) + _path_columns(_EXP4_PATH_FIELDS) + _EXP4_AUDIO_EXTRA
)
_PRE_SPEED_PATH_FIELDS = ("film", "start_s", "confidence", "latency_ms")
PRE_SPEED_QUERY_CSV_COLUMNS = (
    _CLIP_CSV_COLUMNS + ("portrait",) + _path_columns(_PRE_SPEED_PATH_FIELDS)
)
LEGACY_QUERY_CSV_COLUMNS = _CLIP_CSV_COLUMNS + _path_columns(_PRE_SPEED_PATH_FIELDS)

# A film-correct match is also "located" when its start is within
# START_TOLERANCE_S (2.0 s) of the truth: close enough to find the scene,
# chosen before looking at per-clip start errors (docs/notes.md, Counting
# rules). Defined once, in sceneit.fusion, which also uses it for agreement.
START_TOLERANCE_S = fusion.START_TOLERANCE_S

# Report timestamps go to the minute: unique per run, readable in a listing.
REPORT_STAMP_FORMAT = "%Y-%m-%d_%H%M"

# Why 1.96: the two-sided 95% quantile of the standard normal distribution,
# the z in the Wilson score interval (Wilson 1927; see docs/notes.md).
Z_95 = 1.96

# Stacked distortions join their parts with "+", e.g. crop916c+speed125p.
STACK_SEPARATOR = "+"

# Name of the closing row that pools every distortion type.
ALL_ROWS_NAME = "all"

# Printed for any value that cannot be computed (n = 0, or a path not built).
NOT_AVAILABLE = "n/a"

BYTES_PER_MB = 1_048_576

# Outcomes of one query (see classify). Film recall counts CORRECT and
# LOCATED; located recall counts LOCATED only.
LOCATED = "located"  # right film, start within START_TOLERANCE_S
CORRECT = "correct"  # right film, start further off than START_TOLERANCE_S
WRONG_FILM = "wrong_film"
MISS = "miss"
FALSE_ACCEPT = "false_accept"
TRUE_REJECT = "true_reject"
INELIGIBLE = "ineligible"  # e.g. audio for the_immigrant: left out of n

# The speed distortions distort.py makes; each plays at distort.SPEED_FACTOR.
# Any other "speed…" part is unknown and fails loudly in true_speed.
SPEED_DISTORTIONS = ("speed125", "speed125p")
SPEED_PREFIX = "speed"

# Query orientation groups (clip width < height is portrait).
LANDSCAPE = "landscape"
PORTRAIT = "portrait"


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ManifestRow:
    """One query clip as listed in data/manifest.csv."""

    path: Path
    film_id: str
    true_start_s: float
    distortion_type: str
    in_catalogue: bool
    split: str


@dataclass(frozen=True)
class PathResult:
    """What one path (audio or video) returned for one clip.

    film / start_s / confidence are None when the path produced no hashes for
    the clip or found no index hits at all. eligible is False when the path
    cannot match the clip even in principle: audio for a source film with no
    audio track (the_immigrant), video for a clip with no video stream.
    Ineligible clips are left out of that path's n.

    no_hashes is True for an audio result that was queried but gave no
    hashes at all (e.g. gertie_the_dinosaur's silent track). Such a clip is
    not tested either, so it is also ineligible (count_untested_audio).
    """

    eligible: bool
    film: str | None
    start_s: float | None
    confidence: float | None
    latency_ms: float | None
    speed: float | None = None          # None in CSVs from before line fitting
    fit: str | None = None              # sceneit.voting.FIT_*
    refits: int | None = None           # None in CSVs from before the refit
    tight_inliers: int | None = None    # audio only
    query_hashes: int | None = None     # audio only
    pair_votes: int | None = None       # audio only, from experiment 4c
    confirm: ConfirmInfo | None = None  # audio only, from experiment 5 (step B1b)
    no_hashes: bool = False             # audio only: queried, no hashes, so n = 0
    line_valid: bool | None = None      # from step F1; None without a film or in older CSVs
    other_films: float | None = None    # video only, from step F1


@dataclass(frozen=True)
class QueryRecord:
    """One manifest row and what each path returned for it.

    portrait is True for a clip taller than wide, None when it has no video.
    """

    row: ManifestRow
    audio: PathResult
    video: PathResult
    portrait: bool | None

    def path(self, name: str) -> PathResult:
        assert name in PATHS, name
        return self.audio if name == AUDIO else self.video


@dataclass(frozen=True)
class Proportion:
    """k successes out of n trials."""

    k: int
    n: int

    def __post_init__(self) -> None:
        assert 0 <= self.k <= self.n, f"bad proportion {self.k}/{self.n}"

    @property
    def value(self) -> float | None:
        return self.k / self.n if self.n else None

    @property
    def interval(self) -> tuple[float, float] | None:
        return wilson_interval(self.k, self.n)


@dataclass(frozen=True)
class DistortionSummary:
    """Metrics for one path on one distortion type (or the pooled 'all' row)."""

    distortion: str
    recall: Proportion       # film recall: right film, any start
    located: Proportion      # right film and |start error| <= START_TOLERANCE_S
    wrong_film: Proportion
    false_accept: Proportion
    start_errors_s: tuple[float, ...]
    speed_errors: tuple[float, ...] = ()

    @property
    def mean_start_error_s(self) -> float | None:
        if not self.start_errors_s:
            return None
        return statistics.fmean(self.start_errors_s)

    @property
    def mean_speed_error(self) -> float | None:
        if not self.speed_errors:
            return None
        return statistics.fmean(self.speed_errors)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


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


def source_has_audio(film_ids: Iterable[str]) -> dict[str, bool]:
    """Probe each source film in data/raw/ once: does it have an audio track?"""
    return {
        film_id: media.has_audio(raw_film_path(film_id))
        for film_id in sorted(set(film_ids))
    }


# ---------------------------------------------------------------------------
# Running queries
# ---------------------------------------------------------------------------


def clip_is_portrait(clip: Path | str) -> bool:
    """True when the clip's video is taller than wide (stored pixels)."""
    width, height = media.video_size(clip)
    return width < height


def _timed_query(query_fn, conn, clip: Path, eligible: bool) -> PathResult:
    """Run one path's query on a clip and time it (decode + hash + lookup), in ms.

    An ineligible video clip is not queried (there is nothing to decode). An
    ineligible audio clip is still queried, as in experiment 1, and comes back
    empty.
    """
    if conn is None:
        return PathResult(eligible, None, None, None, None)
    started = time.perf_counter()
    result = query_fn(conn, clip)
    latency_ms = (time.perf_counter() - started) * 1000.0
    has_result = result is not None and result.film_id is not None
    return PathResult(
        eligible=eligible,
        film=result.film_id if has_result else None,
        start_s=result.start_s if has_result else None,
        confidence=result.confidence if result is not None else None,
        latency_ms=latency_ms,
        speed=result.speed if has_result else None,
        fit=result.fit if has_result else None,
        refits=result.refits if has_result else None,
        tight_inliers=result.tight_inliers if result is not None else None,
        query_hashes=result.query_hashes if result is not None else None,
        pair_votes=result.pair_votes if result is not None else None,
        confirm=getattr(result, "confirm", None) if result is not None else None,
        line_valid=result.line_valid if has_result else None,
        other_films=result.other_films if has_result else None,
    )


def count_untested_audio(result: PathResult) -> PathResult:
    """An audio result that was queried but gave no hashes counts as n = 0.

    Definition change (2026-11-29): such a clip, in or out of the catalogue,
    is neither a miss nor a true reject; the audio path never saw it, like a
    source with no audio track. A queried clip with no hashes has a latency
    but no confidence (a clip with hashes but no index hits has 0.0).
    """
    queried_without_hashes = result.latency_ms is not None and result.confidence is None
    if not (result.eligible and queried_without_hashes):
        return result
    return replace(result, eligible=False, no_hashes=True)


def run_query(
    audio_conn, video_conn, row: ManifestRow, audio_eligible: bool,
    audio_threshold: float = fusion.DEFAULT_THRESHOLDS.audio,
) -> QueryRecord:
    """Query one clip on both paths. audio_threshold: the audio cascade's
    threshold, the same one the run's fusion judges audio by (F3c)."""
    video_eligible = media.has_video(row.path)

    def audio_query(conn, clip):
        return query_index(conn, clip, accept_threshold=audio_threshold)
    return QueryRecord(
        row=row,
        portrait=clip_is_portrait(row.path) if video_eligible else None,
        audio=count_untested_audio(
            _timed_query(audio_query, audio_conn, row.path, audio_eligible)),
        video=_timed_query(
            query_video_index,
            video_conn if video_eligible else None,
            row.path,
            video_eligible,
        ),
    )


def run_queries(
    audio_conn,
    video_conn,
    rows: list[ManifestRow],
    film_audio: dict[str, bool],
    progress: Callable[[str], None] = lambda line: print(line, file=sys.stderr),
    audio_threshold: float = fusion.DEFAULT_THRESHOLDS.audio,
) -> list[QueryRecord]:
    """Run every row through run_query, reporting progress line by line."""
    records = []
    for number, row in enumerate(rows, start=1):
        progress(f"[{number}/{len(rows)}] {row.path.name}")
        records.append(run_query(audio_conn, video_conn, row, film_audio[row.film_id],
                                 audio_threshold))
    return records


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def wilson_interval(k: int, n: int, z: float = Z_95) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials; None when n == 0."""
    assert 0 <= k <= n, f"bad proportion {k}/{n}"
    if n == 0:
        return None
    p = k / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half_width), min(1.0, centre + half_width)


def true_speed(distortion_type: str) -> float:
    """Playback speed of a clip relative to its source film."""
    parts = distortion_type.split(STACK_SEPARATOR)
    speed_parts = [part for part in parts if part.startswith(SPEED_PREFIX)]
    assert all(part in SPEED_DISTORTIONS for part in speed_parts), distortion_type
    assert len(speed_parts) <= 1, distortion_type
    return SPEED_FACTOR if speed_parts else 1.0


@dataclass(frozen=True)
class Decision:
    """One path's (or the fusion's) verdict on one query, as counted."""

    eligible: bool
    film: str | None
    start_s: float | None
    accepted: bool
    speed: float | None = None   # audio and video only
    branch: str | None = None    # fused only (sceneit.fusion.BRANCHES)


def path_answer(record: QueryRecord, path: str,
                thresholds: fusion.Thresholds) -> fusion.PathAnswer:
    """The answer fusion judges for one path: score, threshold and line validity.

    Audio: confidence. Video: other_films for portrait queries, confidence
    for landscape ones. A path that cannot match the clip gives NO_ANSWER.
    """
    result = record.path(path)
    if not result.eligible:
        return fusion.NO_ANSWER
    if path == AUDIO:
        return fusion.audio_answer(result.film, result.start_s, result.confidence,
                                   result.line_valid, thresholds)
    return fusion.video_answer(result.film, result.start_s, result.confidence,
                               result.other_films, result.line_valid, bool(record.portrait),
                               thresholds)


def judged_score(record: QueryRecord, path: str, thresholds: fusion.Thresholds) -> float | None:
    """The score fusion judges on one path, as noise: 0 without a film or for an
    invalid line (fusion rejects both), None when the path never saw the clip."""
    if not record.path(path).eligible:
        return None
    answer = path_answer(record, path, thresholds)
    if answer.film is None or answer.line_valid is False or answer.score is None:
        return 0.0
    return answer.score


def fused_answer(record: QueryRecord, thresholds: fusion.Thresholds) -> fusion.Fused:
    return fusion.fuse(path_answer(record, AUDIO, thresholds),
                       path_answer(record, VIDEO, thresholds))


def decide(record: QueryRecord, path: str, thresholds: fusion.Thresholds) -> Decision:
    """The decision counted for one path; FUSED is always eligible."""
    if path == FUSED:
        fused = fused_answer(record, thresholds)
        return Decision(True, fused.film, fused.start_s, fused.accepted, branch=fused.branch)
    result = record.path(path)
    return Decision(result.eligible, result.film, result.start_s,
                    path_answer(record, path, thresholds).clears(), result.speed)


def classify(row: ManifestRow, decision: Decision) -> str:
    """Name the outcome of one query on one path."""
    if not decision.eligible:
        return INELIGIBLE
    if not row.in_catalogue:
        return FALSE_ACCEPT if decision.accepted else TRUE_REJECT
    if not decision.accepted:
        return MISS
    if decision.film != row.film_id:
        return WRONG_FILM
    start_error = abs(decision.start_s - row.true_start_s)
    return LOCATED if start_error <= START_TOLERANCE_S else CORRECT


def summarise_group(
    name: str, records: list[QueryRecord], path: str, thresholds: fusion.Thresholds
) -> DistortionSummary:
    """Recall, wrong-film, false-accept and start error for one group, one path."""
    decisions = [decide(r, path, thresholds) for r in records]
    outcomes = [classify(r.row, d) for r, d in zip(records, decisions)]
    film_correct = outcomes.count(CORRECT) + outcomes.count(LOCATED)
    positives = film_correct + outcomes.count(WRONG_FILM) + outcomes.count(MISS)
    negatives = outcomes.count(FALSE_ACCEPT) + outcomes.count(TRUE_REJECT)
    film_correct_pairs = [
        (r, d) for r, d, outcome in zip(records, decisions, outcomes)
        if outcome in (CORRECT, LOCATED)
    ]
    start_errors = tuple(abs(d.start_s - r.row.true_start_s) for r, d in film_correct_pairs)
    speed_errors = tuple(
        abs(d.speed - true_speed(r.row.distortion_type))
        for r, d in film_correct_pairs
        if d.speed is not None
    )
    return DistortionSummary(
        distortion=name,
        recall=Proportion(film_correct, positives),
        located=Proportion(outcomes.count(LOCATED), positives),
        wrong_film=Proportion(outcomes.count(WRONG_FILM), positives),
        false_accept=Proportion(outcomes.count(FALSE_ACCEPT), negatives),
        start_errors_s=start_errors,
        speed_errors=speed_errors,
    )


def ordered_distortions(distortion_types: Iterable[str]) -> list[str]:
    """Single distortions first, then stacked ones; alphabetical within each."""
    unique = set(distortion_types)
    single = sorted(d for d in unique if STACK_SEPARATOR not in d)
    stacked = sorted(d for d in unique if STACK_SEPARATOR in d)
    return single + stacked


def summarise(
    records: list[QueryRecord], path: str, thresholds: fusion.Thresholds
) -> list[DistortionSummary]:
    """One summary per distortion type for one path, then a pooled 'all' row."""
    summaries = [
        summarise_group(
            name,
            [r for r in records if r.row.distortion_type == name],
            path,
            thresholds,
        )
        for name in ordered_distortions(r.row.distortion_type for r in records)
    ]
    summaries.append(summarise_group(ALL_ROWS_NAME, records, path, thresholds))
    return summaries


def index_size_mb(db_path: Path | str) -> float:
    """Size of the SQLite index, including its write-ahead log if present."""
    db_path = Path(db_path)
    wal_path = db_path.with_name(db_path.name + "-wal")
    total = db_path.stat().st_size
    if wal_path.exists():
        total += wal_path.stat().st_size
    return total / BYTES_PER_MB


def median_latency_ms(records: list[QueryRecord], path: str) -> float | None:
    """Median per-query time on one path, over the clips that path queried."""
    times = [r.path(path).latency_ms for r in records]
    times = [t for t in times if t is not None]
    return statistics.median(times) if times else None


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def queries_csv_path(split: str, stamp: str, reports_dir: Path = REPORTS_DIR) -> Path:
    """reports/<stamp>_<split>_queries.csv, stamp as REPORT_STAMP_FORMAT."""
    return reports_dir / f"{stamp}_{split}_queries.csv"


def _blank_if_none(value: float | str | None, fmt: str = "") -> str:
    if value is None:
        return ""
    return format(value, fmt)


def _format_bool(value: bool) -> str:
    return "true" if value else "false"


def _blank_if_bool(value: bool | None) -> str:
    return "" if value is None else _format_bool(value)


def _parse_csv_bool(text: str) -> bool:
    assert text in ("true", "false"), text
    return text == "true"


def _path_csv_fields(result: PathResult) -> list[str]:
    return [
        _blank_if_none(result.film),
        _blank_if_none(result.start_s, ".3f"),
        _blank_if_none(result.speed, ".5f"),
        _blank_if_none(result.fit),
        _blank_if_none(result.refits),
        _blank_if_none(result.confidence, ".6f"),
        _blank_if_none(result.latency_ms, ".1f"),
    ]


def _confirm_csv_fields(info: ConfirmInfo | None) -> list[str]:
    if info is None:
        return [""] * len(CONFIRM_FIELDS)
    return [_blank_if_none(getattr(info, name), fmt) for name, _, fmt in CONFIRM_FIELDS]


def _confirm_from_csv(record: dict[str, str]) -> ConfirmInfo | None:
    """ConfirmInfo back from a CSV row; None in older layouts or blank rows."""
    if record.get("audio_route", "") == "":
        return None
    return ConfirmInfo(**{name: _optional(record[f"audio_{name}"], parse)
                          for name, parse, _ in CONFIRM_FIELDS})


def write_queries_csv(records: list[QueryRecord], path: Path) -> None:
    """One row per query, columns QUERY_CSV_COLUMNS, in manifest order.

    Refuses to overwrite: every run keeps its own file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(QUERY_CSV_COLUMNS)
        for r in records:
            writer.writerow([
                r.row.path.as_posix(),
                r.row.film_id,
                f"{r.row.true_start_s:.3f}",
                r.row.distortion_type,
                _format_bool(r.row.in_catalogue),
                "" if r.portrait is None else _format_bool(r.portrait),
                *_path_csv_fields(r.audio),
                *_path_csv_fields(r.video),
                _blank_if_none(r.audio.tight_inliers),
                _blank_if_none(r.audio.query_hashes),
                _blank_if_none(r.audio.pair_votes),
                *_confirm_csv_fields(r.audio.confirm),
                _blank_if_bool(r.audio.line_valid),
                _blank_if_bool(r.video.line_valid),
                _blank_if_none(r.video.other_films, ".6f"),
            ])


def _optional(text: str, parse=float):
    return None if text == "" else parse(text)


def _optional_field(record: dict[str, str], column: str, parse=float):
    """A CSV cell, or None when it is blank or the column is absent (older layouts)."""
    return _optional(record.get(column, ""), parse)


def _path_result_from_csv(record: dict[str, str], path: str, eligible: bool) -> PathResult:
    return PathResult(
        eligible=eligible,
        film=_optional(record[f"{path}_film"], str),
        start_s=_optional(record[f"{path}_start_s"]),
        confidence=_optional(record[f"{path}_confidence"]),
        latency_ms=_optional(record[f"{path}_latency_ms"]),
        speed=_optional_field(record, f"{path}_speed"),
        fit=_optional_field(record, f"{path}_fit", str),
        refits=_optional_field(record, f"{path}_refits", int),
        tight_inliers=_optional_field(record, f"{path}_tight_inliers", int),
        query_hashes=_optional_field(record, f"{path}_query_hashes", int),
        pair_votes=_optional_field(record, f"{path}_pair_votes", int),
        confirm=_confirm_from_csv(record) if path == AUDIO else None,
        line_valid=_optional_field(record, f"{path}_line_valid", _parse_csv_bool),
        other_films=_optional_field(record, f"{path}_other_films"),
    )


def read_queries_csv(
    path: Path | str, rows: list[ManifestRow], film_audio: dict[str, bool]
) -> list[QueryRecord]:
    """Rebuild QueryRecords from a saved queries CSV, without re-querying.

    Each CSV row is joined to its manifest row by clip path. Eligibility and
    orientation are re-derived exactly as run_query derives them (source-film
    audio, ffprobe of the clip), so a saved run can be re-scored under a new
    counting rule. Accepts the current columns and the older layouts
    (EXP5_, EXP4C_, EXP4B_, EXP4_, PRE_SPEED_ and LEGACY_QUERY_CSV_COLUMNS).
    """
    by_path = {row.path.as_posix(): row for row in rows}
    records = []
    with Path(path).open(newline="") as fh:
        reader = csv.DictReader(fh)
        columns = tuple(reader.fieldnames or ())
        assert columns in (
            QUERY_CSV_COLUMNS,
            EXP5_QUERY_CSV_COLUMNS,
            EXP4C_QUERY_CSV_COLUMNS,
            EXP4B_QUERY_CSV_COLUMNS,
            EXP4_QUERY_CSV_COLUMNS,
            PRE_SPEED_QUERY_CSV_COLUMNS,
            LEGACY_QUERY_CSV_COLUMNS,
        ), columns
        for record in reader:
            row = by_path.get(record["path"])
            assert row is not None, f"{record['path']} is not in the manifest split"
            video_eligible = media.has_video(row.path)
            records.append(QueryRecord(
                row=row,
                audio=count_untested_audio(
                    _path_result_from_csv(record, AUDIO, film_audio[row.film_id])),
                video=_path_result_from_csv(record, VIDEO, video_eligible),
                portrait=clip_is_portrait(row.path) if video_eligible else None,
            ))
    assert len(records) == len(rows), f"{len(records)} CSV rows for {len(rows)} manifest rows"
    return records


def format_proportion(proportion: Proportion) -> str:
    """'0.884[0.756-0.950]', or n/a when n == 0."""
    if proportion.n == 0:
        return NOT_AVAILABLE
    low, high = proportion.interval
    return f"{proportion.value:.3f}[{low:.3f}-{high:.3f}]"


def _format_with_n(proportion: Proportion) -> str:
    return f"{format_proportion(proportion)} n={proportion.n}"


def _format_seconds(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.3f}"


def _recall_table(
    name: str, by_path: dict[str, list[DistortionSummary]], measure: str
) -> list[str]:
    """One recall table; measure is the DistortionSummary field to show."""
    columns = ",".join(f"{path}_n,{path}" for path in REPORT_PATHS)
    rows = list(zip(*(by_path[path] for path in REPORT_PATHS)))
    lines = [f"{name}[{len(rows)}]{{distortion,{columns}}}:"]
    for summaries in rows:
        assert len({s.distortion for s in summaries}) == 1
        cells = [f"{getattr(s, measure).n},{format_proportion(getattr(s, measure))}"
                 for s in summaries]
        lines.append(f"  {summaries[0].distortion},{','.join(cells)}")
    return lines


def _orientation_table(records: list[QueryRecord], thresholds: fusion.Thresholds) -> list[str]:
    """False-accept rate per path and fused, split by landscape and portrait queries."""
    groups = {LANDSCAPE: False, PORTRAIT: True}
    lines = [f"false_accept_by_orientation[{len(groups)}]"
             f"{{orientation,{','.join(REPORT_PATHS)}}}:"]
    for name, portrait in groups.items():
        group = [r for r in records if r.portrait is portrait]
        cells = [
            _format_with_n(summarise_group(name, group, path, thresholds).false_accept)
            for path in REPORT_PATHS
        ]
        lines.append(f"  {name},{','.join(cells)}")
    return lines


def _failures_table(path: str, summaries: list[DistortionSummary]) -> list[str]:
    lines = [
        f"{path}_failures[{len(summaries)}]"
        "{distortion,wrong_film,false_accept,start_err_s}:"
    ]
    for s in summaries:
        lines.append(
            f"  {s.distortion},{_format_with_n(s.wrong_film)},"
            f"{_format_with_n(s.false_accept)},{_format_seconds(s.mean_start_error_s)}"
        )
    return lines


def _speed_table(by_path: dict[str, list[DistortionSummary]]) -> list[str]:
    """Mean |estimated − true speed| per distortion, per path, over film-correct
    accepted queries (the same queries as start error)."""
    audio, video = by_path[AUDIO], by_path[VIDEO]
    lines = [f"speed[{len(audio)}]{{distortion,audio,video}}:"]
    for a, v in zip(audio, video):
        assert a.distortion == v.distortion
        cells = [
            f"{_format_speed(s.mean_speed_error)} n={len(s.speed_errors)}" for s in (a, v)
        ]
        lines.append(f"  {a.distortion},{','.join(cells)}")
    return lines


def _format_speed(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.4f}"


def _format_ms(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.1f}"


def _format_mb(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.1f}"


def _totals(
    records: list[QueryRecord], index_mb: dict[str, float | None], csv_path: Path
) -> list[str]:
    positives = [r for r in records if r.row.in_catalogue]
    negatives = [r for r in records if not r.row.in_catalogue]
    no_audio = sum(1 for r in positives if not r.audio.eligible and not r.audio.no_hashes)
    no_video = sum(1 for r in positives if not r.video.eligible)
    lines = [
        "totals:",
        f"  positives: {len(positives)} (no-audio {no_audio}, no-video {no_video})",
        f"  negatives: {len(negatives)}",
        f"  audio_no_hashes: positives={sum(r.audio.no_hashes for r in positives)} "
        f"negatives={sum(r.audio.no_hashes for r in negatives)}",
    ]
    for path in PATHS:
        lines.append(f"  {path}_index_mb: {_format_mb(index_mb[path])}")
        lines.append(
            f"  {path}_latency_ms_median: {_format_ms(median_latency_ms(records, path))}"
        )
    rejected = {
        path: sum(1 for r in records if r.path(path).fit == FIT_REJECTED) for path in PATHS
    }
    capped = {
        path: sum(1 for r in records if r.path(path).refits == MAX_REFITS) for path in PATHS
    }
    lines.append(f"  fit_rejected: audio={rejected[AUDIO]} video={rejected[VIDEO]}")
    lines.append(f"  refit_capped: audio={capped[AUDIO]} video={capped[VIDEO]}")
    lines.append(f"  queries_csv: {csv_path.as_posix()}")
    return lines


def _branch_table(records: list[QueryRecord], thresholds: fusion.Thresholds) -> list[str]:
    """How often each fusion branch decided, over every query."""
    counts = {b: 0 for b in fusion.BRANCHES}
    for r in records:
        counts[fused_answer(r, thresholds).branch] += 1
    lines = [f"fusion_branches[{len(counts)}]{{branch,n}}:"]
    return lines + [f"  {branch},{n}" for branch, n in counts.items()]


def _answer_text(answer: fusion.PathAnswer) -> str:
    """'film@start/score' or n/a."""
    if answer.film is None:
        return NOT_AVAILABLE
    score = NOT_AVAILABLE if answer.score is None else f"{answer.score:.4f}"
    return f"{answer.film}@{answer.start_s:.1f}/{score}"


def _named_failures(records: list[QueryRecord], thresholds: fusion.Thresholds) -> list[str]:
    """Every false accept and wrong film, by clip, for each path and fused."""
    found = {FALSE_ACCEPT: [], WRONG_FILM: []}
    for path in REPORT_PATHS:
        for r in records:
            d = decide(r, path, thresholds)
            outcome = classify(r.row, d)
            if outcome in found:
                found[outcome].append(f"  {path},{r.row.path.name},{r.row.film_id},"
                                      f"{d.film},{d.start_s:.1f}")
    lines = [f"false_accepts[{len(found[FALSE_ACCEPT])}]{{path,clip,true_film,film,start_s}}:"]
    lines += found[FALSE_ACCEPT]
    lines.append(f"wrong_films[{len(found[WRONG_FILM])}]{{path,clip,true_film,film,start_s}}:")
    return lines + found[WRONG_FILM]


def _located(record: QueryRecord, answer: fusion.PathAnswer) -> bool:
    return (record.row.in_catalogue and answer.film == record.row.film_id
            and abs(answer.start_s - record.row.true_start_s) <= START_TOLERANCE_S)


def _disagreement_table(records: list[QueryRecord], thresholds: fusion.Thresholds) -> list[str]:
    """Queries where both paths cleared but disagreed: both answers and who was right."""
    lines = []
    for r in records:
        fused = fused_answer(r, thresholds)
        if fused.branch not in (fusion.DISAGREE_AUDIO, fusion.DISAGREE_VIDEO):
            continue
        audio, video = path_answer(r, AUDIO, thresholds), path_answer(r, VIDEO, thresholds)
        right = [name for name, a in ((AUDIO, audio), (VIDEO, video)) if _located(r, a)]
        lines.append(f"  {r.row.path.name},{fused.branch},{_answer_text(audio)},"
                     f"{_answer_text(video)},{'+'.join(right) or 'neither'}")
    return [f"fused_disagreements[{len(lines)}]{{clip,branch,audio,video,right}}:"] + lines


def format_report(
    split: str,
    seed: int,
    thresholds: fusion.Thresholds,
    records: list[QueryRecord],
    index_mb: dict[str, float | None],
    csv_path: Path,
) -> str:
    """The full AXI report for one evaluation run, ending in a newline.

    index_mb values may be None (a re-scored CSV does not record index size).
    """
    by_path = {path: summarise(records, path, thresholds) for path in REPORT_PATHS}
    lines = [
        f"evaluate: split={split} seed={seed} queries={len(records)} "
        f"audio_threshold={thresholds.audio} video_threshold={thresholds.landscape} "
        f"portrait_threshold={thresholds.portrait}"
    ]
    lines += _recall_table("results", by_path, "recall")
    lines += _recall_table("located", by_path, "located")
    for path in REPORT_PATHS:
        lines += _failures_table(path, by_path[path])
    lines += _speed_table(by_path)
    lines += _orientation_table(records, thresholds)
    lines += _branch_table(records, thresholds)
    lines += _named_failures(records, thresholds)
    lines += _disagreement_table(records, thresholds)
    lines += _totals(records, index_mb, csv_path)
    lines += [
        "help[2]:",
        "  Run `sceneit query <clip>`",
        "  Run `sceneit evaluate --split test --milestone`",
    ]
    return "\n".join(lines) + "\n"
