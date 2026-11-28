"""Evaluate the matcher on one manifest split.

Runs query_index on every manifest row of a split, keeps one QueryRecord per
query, and turns the records into the metric tables AGENTS.md asks for:
recall per path, wrong-film and false-accept rates, start-time error, index
size and query latency. Every proportion carries n and a Wilson 95% interval.

Only the audio path exists so far; video and fused columns print n/a.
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

# One row per query in reports/<date>_<split>_queries.csv.
QUERY_CSV_COLUMNS = (
    "path",
    "film_id",
    "true_start",
    "distortion_type",
    "in_catalogue",
    "returned_film",
    "returned_start_s",
    "confidence",
    "latency_ms",
)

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
NO_AUDIO = "no_audio"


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
class QueryRecord:
    """What the matcher returned for one manifest row.

    returned_film / returned_start_s / confidence are None when the clip gave
    no fingerprint hashes (no audio) or no index hits at all.
    audio_eligible is False when the source film has no audio track, so the
    audio path cannot match it even in principle (the_immigrant).
    """

    row: ManifestRow
    audio_eligible: bool
    returned_film: str | None
    returned_start_s: float | None
    confidence: float | None
    latency_ms: float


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
    """Metrics for one distortion type (or the pooled 'all' row)."""

    distortion: str
    audio_recall: Proportion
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


def run_query(conn, row: ManifestRow, audio_eligible: bool) -> QueryRecord:
    """Query one clip and time it (decode + fingerprint + lookup), in ms."""
    started = time.perf_counter()
    result = query_index(conn, row.path)
    latency_ms = (time.perf_counter() - started) * 1000.0

    has_result = result is not None and result.film_id is not None
    return QueryRecord(
        row=row,
        audio_eligible=audio_eligible,
        returned_film=result.film_id if has_result else None,
        returned_start_s=result.start_s if has_result else None,
        confidence=result.confidence if result is not None else None,
        latency_ms=latency_ms,
    )


def run_queries(
    conn,
    rows: list[ManifestRow],
    film_audio: dict[str, bool],
    progress: Callable[[str], None] = lambda line: print(line, file=sys.stderr),
) -> list[QueryRecord]:
    """Run every row through run_query, reporting progress line by line."""
    records = []
    for number, row in enumerate(rows, start=1):
        progress(f"[{number}/{len(rows)}] {row.path.name}")
        records.append(run_query(conn, row, film_audio[row.film_id]))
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


def is_accepted(record: QueryRecord, threshold: float) -> bool:
    """A film came back with confidence at or above the threshold."""
    return (
        record.returned_film is not None
        and record.confidence is not None
        and record.confidence >= threshold
    )


def classify(record: QueryRecord, threshold: float) -> str:
    """Name the outcome of one query for the audio path."""
    if not record.audio_eligible:
        return NO_AUDIO
    accepted = is_accepted(record, threshold)
    if not record.row.in_catalogue:
        return FALSE_ACCEPT if accepted else TRUE_REJECT
    if not accepted:
        return MISS
    return CORRECT if record.returned_film == record.row.film_id else WRONG_FILM


def summarise_group(
    name: str, records: list[QueryRecord], threshold: float
) -> DistortionSummary:
    """Recall, wrong-film, false-accept and start error for one group of queries."""
    outcomes = [classify(r, threshold) for r in records]
    positives = outcomes.count(CORRECT) + outcomes.count(WRONG_FILM) + outcomes.count(MISS)
    negatives = outcomes.count(FALSE_ACCEPT) + outcomes.count(TRUE_REJECT)
    start_errors = tuple(
        abs(r.returned_start_s - r.row.true_start_s)
        for r, outcome in zip(records, outcomes)
        if outcome == CORRECT
    )
    return DistortionSummary(
        distortion=name,
        audio_recall=Proportion(outcomes.count(CORRECT), positives),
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


def summarise(records: list[QueryRecord], threshold: float) -> list[DistortionSummary]:
    """One summary per distortion type, then a pooled 'all' row."""
    summaries = [
        summarise_group(
            name,
            [r for r in records if r.row.distortion_type == name],
            threshold,
        )
        for name in ordered_distortions(r.row.distortion_type for r in records)
    ]
    summaries.append(summarise_group(ALL_ROWS_NAME, records, threshold))
    return summaries


def index_size_mb(db_path: Path | str) -> float:
    """Size of the SQLite index, including its write-ahead log if present."""
    db_path = Path(db_path)
    wal_path = db_path.with_name(db_path.name + "-wal")
    total = db_path.stat().st_size
    if wal_path.exists():
        total += wal_path.stat().st_size
    return total / BYTES_PER_MB


def median_latency_ms(records: list[QueryRecord]) -> float:
    assert records, "no queries to time"
    return statistics.median(r.latency_ms for r in records)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def queries_csv_path(split: str, date_iso: str, reports_dir: Path = REPORTS_DIR) -> Path:
    return reports_dir / f"{date_iso}_{split}_queries.csv"


def _blank_if_none(value: float | str | None, fmt: str = "") -> str:
    if value is None:
        return ""
    return format(value, fmt)


def write_queries_csv(records: list[QueryRecord], path: Path) -> None:
    """One row per query, columns QUERY_CSV_COLUMNS, in manifest order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(QUERY_CSV_COLUMNS)
        for r in records:
            writer.writerow([
                r.row.path.as_posix(),
                r.row.film_id,
                f"{r.row.true_start_s:.3f}",
                r.row.distortion_type,
                "true" if r.row.in_catalogue else "false",
                _blank_if_none(r.returned_film),
                _blank_if_none(r.returned_start_s, ".3f"),
                _blank_if_none(r.confidence, ".6f"),
                f"{r.latency_ms:.1f}",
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


def _results_table(summaries: list[DistortionSummary]) -> list[str]:
    lines = [f"results[{len(summaries)}]{{distortion,n,audio,video,fused}}:"]
    for s in summaries:
        lines.append(
            f"  {s.distortion},{s.audio_recall.n},{format_proportion(s.audio_recall)},"
            f"{NOT_AVAILABLE},{NOT_AVAILABLE}"
        )
    return lines


def _failures_table(summaries: list[DistortionSummary]) -> list[str]:
    lines = [f"failures[{len(summaries)}]{{distortion,wrong_film,false_accept,start_err_s}}:"]
    for s in summaries:
        lines.append(
            f"  {s.distortion},{_format_with_n(s.wrong_film)},"
            f"{_format_with_n(s.false_accept)},{_format_seconds(s.mean_start_error_s)}"
        )
    return lines


def _totals(
    records: list[QueryRecord], index_mb: float, csv_path: Path
) -> list[str]:
    positives = [r for r in records if r.row.in_catalogue]
    no_audio = sum(1 for r in positives if not r.audio_eligible)
    return [
        "totals:",
        f"  positives: {len(positives)} (audio-eligible {len(positives) - no_audio},"
        f" no-audio {no_audio})",
        f"  negatives: {len(records) - len(positives)}",
        f"  index_mb: {index_mb:.1f}",
        f"  latency_ms_median: {median_latency_ms(records):.1f}",
        f"  queries_csv: {csv_path.as_posix()}",
    ]


def format_report(
    split: str,
    seed: int,
    threshold: float,
    records: list[QueryRecord],
    index_mb: float,
    csv_path: Path,
) -> str:
    """The full AXI report for one evaluation run, ending in a newline."""
    summaries = summarise(records, threshold)
    lines = [f"evaluate: split={split} seed={seed} queries={len(records)} threshold={threshold}"]
    lines += _results_table(summaries)
    lines += _failures_table(summaries)
    lines += _totals(records, index_mb, csv_path)
    lines += [
        "help[2]:",
        "  Run `sceneit query <clip>`",
        "  Run `sceneit evaluate --split test --milestone`",
    ]
    return "\n".join(lines) + "\n"
