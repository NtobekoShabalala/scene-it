#!/usr/bin/env python3
"""Step F1 check: the matcher's fusion inputs equal step F0c's measured values.

Run from the project root:

    .venv/bin/python scripts/check_fusion_inputs.py <queries_csv> <f0c_signals_csv>

<queries_csv> is a `sceneit evaluate` CSV with the F1 columns; the F0c CSV is
from scripts/measure_line_signals.py. For every row F0c measured, P0 (the
normal query) is compared with the evaluate row of the same clip:
- video rows: video_other_films (6 decimals) and video_line_valid;
- audio rows: audio_line_valid.
Prints k/n per check and every mismatch. Reads CSVs only; no clip is queried.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_line_signals as f0c  # noqa: E402  (sibling script)

AUDIO = "audio"
CHECKS = ("video_other_films", "video_line_valid", "audio_line_valid")


def f0c_value(column: str, p) -> str:
    """F0c's P0 value as the evaluate CSV writes it ('' without a film)."""
    if p.film is None:
        return ""
    if column == "video_other_films":
        return f"{p.other_films:.6f}"
    return "true" if p.valid else "false"


def compare(queries: dict[str, dict[str, str]], rows) -> tuple[dict, list]:
    """({check: [same, n]}, [(path, column, queries value, f0c value)])."""
    counts = {c: [0, 0] for c in CHECKS}
    mismatches = []
    for r in rows:
        columns = ("audio_line_valid",) if r.group == AUDIO else CHECKS[:2]
        record = queries.get(r.path)
        for column in columns:
            got = None if record is None else record.get(column)
            want = f0c_value(column, r.passes[0])
            counts[column][1] += 1
            if got == want:
                counts[column][0] += 1
            else:
                mismatches.append((r.path, column, got, want))
    return counts, sorted(mismatches)


def report(queries_csv: Path, f0c_csv: Path) -> str:
    with queries_csv.open(newline="") as fh:
        queries = {row["path"]: row for row in csv.DictReader(fh)}
    counts, mismatches = compare(queries, f0c.read_rows(f0c_csv))
    lines = [f"fusion_inputs: queries_csv={queries_csv.as_posix()} f0c_csv={f0c_csv.as_posix()}",
             f"checks[{len(CHECKS)}]{{check,same,n}}:"]
    lines += [f"  {c},{same},{n}" for c, (same, n) in counts.items()]
    lines.append(f"mismatches[{len(mismatches)}]{{path,column,queries,f0c}}:")
    lines += [f"  {Path(p).name},{c},{got},{want}" for p, c, got, want in mismatches]
    lines += ["help[1]:", "  Run `sceneit evaluate --split dev`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("f0c_csv", type=Path)
    args = parser.parse_args(argv)
    try:
        print(report(args.queries_csv, args.f0c_csv), end="")
    except (OSError, ValueError, KeyError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Pass an F1 evaluate CSV and an F0c signals CSV")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
