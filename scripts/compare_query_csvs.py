#!/usr/bin/env python3
"""Per-clip identity of two `sceneit evaluate` per-query CSVs.

Run from the project root:

    .venv/bin/python scripts/compare_query_csvs.py <before_csv> <after_csv>

For a change that must not alter results (a performance change), every row
must be identical. Rows are matched by `path` and compared as text on every
column except the latency columns (`*_latency_ms`), which are expected to
change. Both CSVs must have the same columns and the same clips.

    .venv/bin/python scripts/compare_query_csvs.py --common-columns <before_csv> <after_csv>

--common-columns compares only the columns both CSVs have, for runs whose
layout changed (an experiment, not an identity check); the columns found in
only one CSV are listed.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

KEY_COLUMN = "path"
IGNORED_SUFFIX = "_latency_ms"


class CompareError(Exception):
    """The CSVs cannot be compared; the message says why."""


def read_rows(csv_path: Path) -> tuple[list[str], dict[str, dict[str, str]]]:
    """(columns, rows by path)."""
    with csv_path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        rows = {row[KEY_COLUMN]: row for row in reader}
        return list(reader.fieldnames or []), rows


def compared_columns(before: list[str], after: list[str], common: bool = False) -> list[str]:
    if before != after and not common:
        raise CompareError(f"columns differ: {sorted(set(before) ^ set(after))}")
    return [c for c in before
            if c in after and c != KEY_COLUMN and not c.endswith(IGNORED_SUFFIX)]


def only_in_one(before: list[str], after: list[str]) -> list[str]:
    return sorted(set(before) ^ set(after))


def differences(before_csv: Path, after_csv: Path,
                common: bool = False) -> tuple[int, list[tuple[str, str, str, str]]]:
    """(clips compared, sorted (path, column, before, after) for every differing cell)."""
    before_columns, before = read_rows(before_csv)
    after_columns, after = read_rows(after_csv)
    columns = compared_columns(before_columns, after_columns, common)
    if before.keys() != after.keys():
        raise CompareError(f"clips differ: {len(before.keys() ^ after.keys())} paths in only one CSV")
    found = [
        (path, column, before[path][column], after[path][column])
        for path in sorted(before)
        for column in columns
        if before[path][column] != after[path][column]
    ]
    return len(before), found


def report(before_csv: Path, after_csv: Path, common: bool = False) -> str:
    total, found = differences(before_csv, after_csv, common)
    identical = total - len({path for path, *_ in found})
    lines = [
        f"before_csv: {before_csv.as_posix()}",
        f"after_csv: {after_csv.as_posix()}",
    ]
    if common:
        extra = only_in_one(read_rows(before_csv)[0], read_rows(after_csv)[0])
        lines.append(f"columns_not_compared[{len(extra)}]: {','.join(extra)}")
    lines += [
        f"identical: {identical}/{total}",
        f"differences[{len(found)}]{{path,column,before,after}}:",
    ]
    lines += [f"  {path},{column},{old},{new}" for path, column, old, new in found]
    lines += ["help[1]:", "  Run `sceneit evaluate --split dev --seed 1234`"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before_csv", type=Path)
    parser.add_argument("after_csv", type=Path)
    parser.add_argument("--common-columns", action="store_true")
    args = parser.parse_args()
    try:
        print(report(args.before_csv, args.after_csv, args.common_columns), end="")
    except (CompareError, OSError, KeyError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Compare two per-query CSVs from `sceneit evaluate` on the same split")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
