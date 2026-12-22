#!/usr/bin/env python3
"""Print every decision of one `sceneit evaluate` CSV, for a before/after diff.

Run from the project root, once before a counting-rule change and once after:

    .venv/bin/python scripts/dump_decisions.py <queries_csv> --split dev > <out>

For a change to how saved results are judged (task D-1): compare_decisions.py
judges each CSV by the rule that goes with it (evaluate.csv_rule), as this does,
so it cannot show a change of the counting code.
No clip is queried again. With --without-film-images the run is judged with
the two-film-images rule off (evaluate.without_film_images), as the code before
experiment 7 judged it (task RW-4). Printed, sorted by clip:
- decisions: per clip, the outcome on each path as compare_decisions.py writes
  it, and the fused start;
- untested_audio: clips left out of the audio column (n = 0) whose audio path
  still named a film, with the audio score fusion could be given.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_decisions  # noqa: E402  (sibling script)

from sceneit import evaluate, fusion  # noqa: E402


def _sorted(records: list[evaluate.QueryRecord]) -> list[evaluate.QueryRecord]:
    return sorted(records, key=lambda r: r.row.path.as_posix())


def _number(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def decision_lines(records, thresholds: fusion.Thresholds) -> list[str]:
    lines = [f"decisions[{len(records)}]{{clip,audio,video,fused,fused_start_s}}:"]
    for r in _sorted(records):
        keys = [compare_decisions.decision_key(r, path, thresholds).text()
                for path in evaluate.REPORT_PATHS]
        start = evaluate.fused_answer(r, thresholds).start_s
        lines.append(f"  {r.row.path.name},{','.join(keys)},{_number(start, '.3f')}")
    return lines


def untested_audio_lines(records) -> list[str]:
    untested = [r for r in _sorted(records)
                if not r.audio.eligible and r.audio.film is not None]
    lines = [f"untested_audio[{len(untested)}]{{clip,film,score,line_valid}}:"]
    return lines + [f"  {r.row.path.name},{r.audio.film},"
                    f"{_number(r.audio.confidence, '.6f')},{r.audio.line_valid}"
                    for r in untested]


RULE_OFF_NOTE = " (film images ignored)"


def format_report(csv_path: Path, records, rule: evaluate.CsvRule,
                  rule_off: bool = False) -> str:
    thresholds = rule.thresholds
    if rule_off:
        records = evaluate.without_film_images(records)
    note = RULE_OFF_NOTE if rule_off else ""
    lines = [f"queries_csv: {csv_path.as_posix()}{note}",
             f"thresholds: audio={thresholds.audio} landscape={thresholds.landscape} "
             f"portrait={thresholds.portrait}", rule.text()]
    lines += untested_audio_lines(records)
    lines += decision_lines(records, thresholds)
    lines += ["help[1]:", "  Run `scripts/rescore_queries.py --csv <queries_csv>`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    parser.add_argument("--without-film-images", action="store_true",
                        help="judge with the two-film-images rule off (before experiment 7)")
    args = parser.parse_args(argv)
    try:
        rows = evaluate.load_manifest(args.manifest, args.split)
        film_audio = evaluate.source_has_audio(row.film_id for row in rows)
        records = evaluate.read_queries_csv(args.queries_csv, rows, film_audio)
        report = format_report(args.queries_csv, records, evaluate.csv_rule(args.queries_csv),
                               rule_off=args.without_film_images)
    except (OSError, AssertionError, KeyError, ValueError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Pass a per-query CSV from `sceneit evaluate` on the same split")
        return 1
    print(report, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
