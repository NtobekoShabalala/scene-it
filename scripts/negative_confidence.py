#!/usr/bin/env python3
"""Highest confidence among negative queries, before vs after, per path.

Run from the project root:

    .venv/bin/python scripts/negative_confidence.py <before_csv> <after_csv>

Both arguments are `sceneit evaluate` per-query CSVs. A negative is a query
whose source film is not indexed (in_catalogue = false), so whatever
confidence it reaches is noise: the highest one is how low a threshold may
go without a false accept. Video is split by landscape and portrait queries.
Audio is shown two ways: winning-pair votes / query hashes and tight
inliers / query hashes (hashes within one hop of the fitted line; the
matcher's confidence from experiment 4c). CSVs from before line fitting
have no tight-inlier counts; those cells are n/a. Reads the CSVs only; no clip is queried.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

NOT_AVAILABLE = "n/a"

# (row name, measure passed to score(), portrait filter)
MEASURES = (
    ("audio_votes", "audio_votes", None),
    ("audio_tight", "audio_tight", None),
    ("video_all", "video_confidence", None),
    ("video_landscape", "video_confidence", "false"),
    ("video_portrait", "video_confidence", "true"),
)


def negatives(csv_path: Path) -> list[dict[str, str]]:
    """The CSV rows of queries whose source film is not in the catalogue."""
    with csv_path.open(newline="") as fh:
        return [row for row in csv.DictReader(fh) if row["in_catalogue"] == "false"]


def _number(row: dict[str, str], column: str) -> float | None:
    value = row.get(column, "")
    return None if value == "" else float(value)


def _per_hash(row: dict[str, str], count_column: str) -> float | None:
    """count_column / audio_query_hashes, or None when either is missing."""
    count, hashes = _number(row, count_column), _number(row, "audio_query_hashes")
    if count is None or not hashes:
        return None
    return count / hashes


def score(row: dict[str, str], measure: str) -> float | None:
    """One row's score for a measure; None when the CSV cannot give it."""
    if measure == "audio_votes":
        if "audio_pair_votes" not in row:
            # Before experiment 4c audio_confidence was the pair-vote ratio.
            return _number(row, "audio_confidence")
        return _per_hash(row, "audio_pair_votes")
    if measure == "audio_tight":
        return _per_hash(row, "audio_tight_inliers")
    return _number(row, measure)


def highest(rows: list[dict[str, str]], column: str, portrait: str | None) -> tuple[float | None, int]:
    """(highest score, n rows that had a score) over rows matching portrait."""
    scores = [
        score(row, column) for row in rows if portrait is None or row["portrait"] == portrait
    ]
    scores = [s for s in scores if s is not None]
    return (max(scores) if scores else None), len(scores)


def _cell(value: float | None, n: int) -> str:
    return f"{NOT_AVAILABLE if value is None else format(value, '.4f')} n={n}"


def report(before_csv: Path, after_csv: Path) -> str:
    before, after = negatives(before_csv), negatives(after_csv)
    lines = [
        f"negatives: before={len(before)} after={len(after)}",
        f"max_negative_confidence[{len(MEASURES)}]{{measure,before,after}}:",
    ]
    for name, column, portrait in MEASURES:
        cells = [_cell(*highest(rows, column, portrait)) for rows in (before, after)]
        lines.append(f"  {name},{','.join(cells)}")
    lines += [
        f"before_csv: {before_csv.as_posix()}",
        f"after_csv: {after_csv.as_posix()}",
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before_csv", type=Path)
    parser.add_argument("after_csv", type=Path)
    args = parser.parse_args()
    print(report(args.before_csv, args.after_csv), end="")


if __name__ == "__main__":
    main()
