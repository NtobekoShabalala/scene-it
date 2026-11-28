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
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from sceneit import media
from sceneit.index import query_index
from sceneit.ingest import raw_film_path
from sceneit.video_index import query_video_index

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

# Per-path fields of each query, in CSV order (prefixed with the path name).
PATH_CSV_FIELDS = ("film", "start_s", "confidence", "latency_ms")

# One row per query in reports/<date>_<HHMM>_<split>_queries.csv.
QUERY_CSV_COLUMNS = (
    "path",
    "film_id",
    "true_start",
    "distortion_type",
    "in_catalogue",
) + tuple(f"{path}_{field}" for path in PATHS for field in PATH_CSV_FIELDS)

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

# Outcomes of one query (see classify).
CORRECT = "correct"
WRONG_FILM = "wrong_film"
MISS = "miss"
FALSE_ACCEPT = "false_accept"
TRUE_REJECT = "true_reject"
INELIGIBLE = "ineligible"  # e.g. audio for the_immigrant: left out of n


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
    """

    eligible: bool
    film: str | None
    start_s: float | None
    confidence: float | None
    latency_ms: float | None


@dataclass(frozen=True)
class QueryRecord:
    """One manifest row and what each path returned for it."""

    row: ManifestRow
    audio: PathResult
    video: PathResult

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
    recall: Proportion
    wrong_film: Proportion
    false_accept: Proportion
    start_errors_s: tuple[float, ...]

    @property
    def mean_start_error_s(self) -> float | None:
        if not self.start_errors_s:
            return None
        return statistics.fmean(self.start_errors_s)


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
    )


def run_query(
    audio_conn, video_conn, row: ManifestRow, audio_eligible: bool
) -> QueryRecord:
    """Query one clip on both paths."""
    video_eligible = media.has_video(row.path)
    return QueryRecord(
        row=row,
        audio=_timed_query(query_index, audio_conn, row.path, audio_eligible),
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
) -> list[QueryRecord]:
    """Run every row through run_query, reporting progress line by line."""
    records = []
    for number, row in enumerate(rows, start=1):
        progress(f"[{number}/{len(rows)}] {row.path.name}")
        records.append(run_query(audio_conn, video_conn, row, film_audio[row.film_id]))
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


def is_accepted(result: PathResult, threshold: float) -> bool:
    """A film came back with confidence at or above the threshold."""
    return (
        result.film is not None
        and result.confidence is not None
        and result.confidence >= threshold
    )


def classify(row: ManifestRow, result: PathResult, threshold: float) -> str:
    """Name the outcome of one query on one path."""
    if not result.eligible:
        return INELIGIBLE
    accepted = is_accepted(result, threshold)
    if not row.in_catalogue:
        return FALSE_ACCEPT if accepted else TRUE_REJECT
    if not accepted:
        return MISS
    return CORRECT if result.film == row.film_id else WRONG_FILM


def summarise_group(
    name: str, records: list[QueryRecord], path: str, threshold: float
) -> DistortionSummary:
    """Recall, wrong-film, false-accept and start error for one group, one path."""
    outcomes = [classify(r.row, r.path(path), threshold) for r in records]
    positives = outcomes.count(CORRECT) + outcomes.count(WRONG_FILM) + outcomes.count(MISS)
    negatives = outcomes.count(FALSE_ACCEPT) + outcomes.count(TRUE_REJECT)
    start_errors = tuple(
        abs(r.path(path).start_s - r.row.true_start_s)
        for r, outcome in zip(records, outcomes)
        if outcome == CORRECT
    )
    return DistortionSummary(
        distortion=name,
        recall=Proportion(outcomes.count(CORRECT), positives),
        wrong_film=Proportion(outcomes.count(WRONG_FILM), positives),
        false_accept=Proportion(outcomes.count(FALSE_ACCEPT), negatives),
        start_errors_s=start_errors,
    )


def ordered_distortions(distortion_types: Iterable[str]) -> list[str]:
    """Single distortions first, then stacked ones; alphabetical within each."""
    unique = set(distortion_types)
    single = sorted(d for d in unique if STACK_SEPARATOR not in d)
    stacked = sorted(d for d in unique if STACK_SEPARATOR in d)
    return single + stacked


def summarise(
    records: list[QueryRecord], path: str, threshold: float
) -> list[DistortionSummary]:
    """One summary per distortion type for one path, then a pooled 'all' row."""
    summaries = [
        summarise_group(
            name,
            [r for r in records if r.row.distortion_type == name],
            path,
            threshold,
        )
        for name in ordered_distortions(r.row.distortion_type for r in records)
    ]
    summaries.append(summarise_group(ALL_ROWS_NAME, records, path, threshold))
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


def _path_csv_fields(result: PathResult) -> list[str]:
    return [
        _blank_if_none(result.film),
        _blank_if_none(result.start_s, ".3f"),
        _blank_if_none(result.confidence, ".6f"),
        _blank_if_none(result.latency_ms, ".1f"),
    ]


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
                "true" if r.row.in_catalogue else "false",
                *_path_csv_fields(r.audio),
                *_path_csv_fields(r.video),
            ])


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


def _results_table(by_path: dict[str, list[DistortionSummary]]) -> list[str]:
    audio, video = by_path[AUDIO], by_path[VIDEO]
    lines = [f"results[{len(audio)}]{{distortion,audio_n,audio,video_n,video,fused}}:"]
    for a, v in zip(audio, video):
        assert a.distortion == v.distortion
        lines.append(
            f"  {a.distortion},{a.recall.n},{format_proportion(a.recall)},"
            f"{v.recall.n},{format_proportion(v.recall)},{NOT_AVAILABLE}"
        )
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


def _format_ms(value: float | None) -> str:
    return NOT_AVAILABLE if value is None else f"{value:.1f}"


def _totals(
    records: list[QueryRecord], index_mb: dict[str, float], csv_path: Path
) -> list[str]:
    positives = [r for r in records if r.row.in_catalogue]
    no_audio = sum(1 for r in positives if not r.audio.eligible)
    no_video = sum(1 for r in positives if not r.video.eligible)
    lines = [
        "totals:",
        f"  positives: {len(positives)} (no-audio {no_audio}, no-video {no_video})",
        f"  negatives: {len(records) - len(positives)}",
    ]
    for path in PATHS:
        lines.append(f"  {path}_index_mb: {index_mb[path]:.1f}")
        lines.append(
            f"  {path}_latency_ms_median: {_format_ms(median_latency_ms(records, path))}"
        )
    lines.append(f"  queries_csv: {csv_path.as_posix()}")
    return lines


def format_report(
    split: str,
    seed: int,
    thresholds: dict[str, float],
    records: list[QueryRecord],
    index_mb: dict[str, float],
    csv_path: Path,
) -> str:
    """The full AXI report for one evaluation run, ending in a newline."""
    by_path = {path: summarise(records, path, thresholds[path]) for path in PATHS}
    lines = [
        f"evaluate: split={split} seed={seed} queries={len(records)} "
        f"audio_threshold={thresholds[AUDIO]} video_threshold={thresholds[VIDEO]}"
    ]
    lines += _results_table(by_path)
    for path in PATHS:
        lines += _failures_table(path, by_path[path])
    lines += _totals(records, index_mb, csv_path)
    lines += [
        "help[2]:",
        "  Run `sceneit query <clip>`",
        "  Run `sceneit evaluate --split test --milestone`",
    ]
    return "\n".join(lines) + "\n"
