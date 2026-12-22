#!/usr/bin/env python3
"""Re-score a saved `sceneit evaluate` CSV under the current counting rules.

Run from the project root:

    .venv/bin/python scripts/rescore_queries.py --csv reports/<stamp>_dev_queries.csv

No clip is queried or opened: the returned film, start and confidence come from
the CSV, and so does the orientation. Judged by the thresholds that go with the
CSV (evaluate.csv_rule, printed as `judged_by`). Prints the same report as
`sceneit evaluate`; index sizes are n/a because the CSV does not record them.

    .venv/bin/python scripts/rescore_queries.py --csv <old_csv> --csv-rows-only

--csv-rows-only scores only the manifest rows the CSV has, for a CSV from
before the manifest grew (step N, 2026-11-29). The count of manifest rows
left out is printed as `manifest_rows_not_in_csv: <n>`. Without it, every
manifest row of the split must be in the CSV.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from sceneit import evaluate
from sceneit.config import DEFAULT_SEED


def rows_in_csv(rows: list[evaluate.ManifestRow],
                csv_path: Path) -> tuple[list[evaluate.ManifestRow], int]:
    """(the manifest rows whose clip is in the CSV, how many were left out)."""
    with csv_path.open(newline="") as fh:
        paths = {record["path"] for record in csv.DictReader(fh)}
    kept = [row for row in rows if row.path.as_posix() in paths]
    return kept, len(rows) - len(kept)


def missing_fusion_inputs(csv_path: Path) -> list[str]:
    """The step-F1 columns (evaluate.FUSION_INPUT_CSV_COLUMNS) the CSV lacks."""
    with csv_path.open(newline="") as fh:
        header = next(csv.reader(fh), [])
    return [c for c in evaluate.FUSION_INPUT_CSV_COLUMNS if c not in header]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path, help="saved queries CSV")
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="seed of the original run")
    parser.add_argument("--csv-rows-only", action="store_true",
                        help="score only the manifest rows the CSV has")
    args = parser.parse_args()

    rows = evaluate.load_manifest(args.manifest, args.split)
    if args.csv_rows_only:
        rows, left_out = rows_in_csv(rows, args.csv)
        print(f"manifest_rows_not_in_csv: {left_out}")
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    records = evaluate.read_queries_csv(args.csv, rows, film_audio)
    missing = missing_fusion_inputs(args.csv)
    if missing:
        print(f"error: {args.csv} has no fusion inputs ({', '.join(missing)}); "
              "it predates step F1, so the experiment-6 rule cannot score it")
        print("help[1]:\n  Run `sceneit evaluate --split dev` for a CSV with the F1 columns")
        sys.exit(1)
    rule = evaluate.csv_rule(args.csv)
    print(rule.text())
    index_mb = {path: None for path in evaluate.PATHS}
    print(evaluate.format_report(
        args.split, args.seed, rule.thresholds, records, index_mb, args.csv,
    ), end="")


if __name__ == "__main__":
    main()
