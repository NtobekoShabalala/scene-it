#!/usr/bin/env python3
"""Set the fusion thresholds from dev noise and write sceneit/fusion_thresholds.py.

Run from the project root:

    .venv/bin/python scripts/set_fusion_thresholds.py \\
        --queries-csv reports/<date>_<HHMM>_dev_queries.csv \\
        --f0c-csv reports/2026-11-29_1318_f0c_signals.csv

Rule (decided 2026-11-29, before any fusion result): per path and signal,
threshold = THRESHOLD_MARGIN × the highest dev noise value. Signals: audio
confidence, landscape video confidence, portrait video other_films. Invalid
lines are rejected (value 0), as the fused decision rejects them.

Noise has two parts (experiment 6b):
- every dev negative's own result, from an evaluate CSV (--queries-csv). The
  value is the score fusion judges (evaluate.path_answer). A path that never
  saw the clip (no audio track, or no hashes) gives no sample.
- every in-catalogue dev clip's runner-up (P1, the true film excluded), from
  the F0c CSV (scripts/measure_line_signals.py --split dev). Only evaluate's
  normal query cannot give that pass.

--csv-rows-only scores only the manifest rows the evaluate CSV has, to
recompute thresholds from an older run; it is reported in the output. The
generated module records both CSVs, the margin and the sample that set each
value; it is never edited by hand. Refuses to run without both CSVs.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_line_signals as f0c  # noqa: E402  (sibling script)
import rescore_queries  # noqa: E402  (sibling script)

from sceneit import evaluate, fusion  # noqa: E402

# Set by the decision above, not tuned.
THRESHOLD_MARGIN = 1.5

# Thresholds are rounded to this many decimals, only to drop float noise
# (1.5 × 0.15 = 0.22499999999999998); far below any measured difference.
THRESHOLD_DECIMALS = 12

MODULE_PATH = Path("sceneit/fusion_thresholds.py")

# The split the thresholds are set on. Never test.
SPLIT = "dev"

NEGATIVE = "negative P0"
RUNNER_UP = "runner-up P1"

# (constant prefix, F0c group, signal, constant suffix)
SIGNALS = (
    ("AUDIO", f0c.f0.AUDIO_GROUP, "conf", "CONFIDENCE"),
    ("LANDSCAPE", f0c.f0.LANDSCAPE_GROUP, "conf", "CONFIDENCE"),
    ("PORTRAIT", f0c.f0.PORTRAIT_GROUP, "other_films", "OTHER_FILMS"),
)


@dataclass(frozen=True)
class NoiseSample:
    value: float
    path: str
    sample: str        # NEGATIVE or RUNNER_UP
    film: str | None


@dataclass(frozen=True)
class NoiseMax:
    prefix: str
    suffix: str
    group: str
    signal: str
    value: float
    clip: str      # file name of the clip that set it
    sample: str    # NEGATIVE or RUNNER_UP
    film: str | None
    n: int         # noise samples in the group
    n_negative: int

    @property
    def threshold(self) -> float:
        return round(THRESHOLD_MARGIN * self.value, THRESHOLD_DECIMALS)


def record_group(record: evaluate.QueryRecord, group: str) -> str | None:
    """The path whose answer is judged in this F0c group, or None if not in it."""
    if group == f0c.f0.AUDIO_GROUP:
        return evaluate.AUDIO
    if record.portrait is None:
        return None
    portrait = group == f0c.f0.PORTRAIT_GROUP
    return evaluate.VIDEO if bool(record.portrait) == portrait else None


def negative_samples(records: list[evaluate.QueryRecord], group: str) -> list[NoiseSample]:
    """Every negative's own answer in one group, scored as fusion scores it.

    An invalid line or no film counts as 0. A path that never saw the clip
    (evaluate's ineligible: no audio track, or no hashes) gives no sample.
    """
    samples = []
    for record in records:
        path = record_group(record, group)
        if record.row.in_catalogue or path is None:
            continue
        score = evaluate.judged_score(record, path, fusion.DEFAULT_THRESHOLDS)
        if score is not None:
            samples.append(NoiseSample(score, record.row.path.as_posix(), NEGATIVE,
                                       record.path(path).film))
    return samples


def runner_up_samples(f0c_rows, group: str, signal: str) -> list[NoiseSample]:
    """Every in-catalogue clip's runner-up (P1) in one group, invalid lines as 0."""
    samples = []
    for r in f0c_rows:
        if r.group != group or not r.in_catalogue:
            continue
        p = r.passes[1]
        samples.append(NoiseSample(f0c.signal_value(signal, p, "valid"), r.path, RUNNER_UP,
                                   p.film))
    return samples


def highest_noise(samples: list[NoiseSample], prefix: str, group: str, signal: str,
                  suffix: str) -> NoiseMax:
    """The highest noise value of one group and signal (ties: first by path)."""
    if not samples:
        raise ValueError(f"no noise samples for {group}")
    top = min(samples, key=lambda s: (-s.value, s.path))
    return NoiseMax(prefix, suffix, group, signal, top.value, Path(top.path).name, top.sample,
                    top.film, len(samples), sum(s.sample == NEGATIVE for s in samples))


def all_noise_max(records: list[evaluate.QueryRecord], f0c_rows) -> list[NoiseMax]:
    return [highest_noise(negative_samples(records, group)
                          + runner_up_samples(f0c_rows, group, signal),
                          prefix, group, signal, suffix)
            for prefix, group, signal, suffix in SIGNALS]


def read_records(queries_csv: Path, manifest: Path,
                 csv_rows_only: bool) -> tuple[list[evaluate.QueryRecord], int]:
    """(the dev records of an evaluate CSV, manifest rows left out of it)."""
    missing = rescore_queries.missing_fusion_inputs(queries_csv)
    if missing:
        raise ValueError(f"{queries_csv} has no fusion inputs ({', '.join(missing)})")
    rows = evaluate.load_manifest(manifest, SPLIT)
    left_out = 0
    if csv_rows_only:
        rows, left_out = rescore_queries.rows_in_csv(rows, queries_csv)
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    return evaluate.read_queries_csv(queries_csv, rows, film_audio), left_out


def _command(queries_csv: Path, f0c_csv: Path, csv_rows_only: bool) -> str:
    flag = " --csv-rows-only" if csv_rows_only else ""
    return (f".venv/bin/python scripts/set_fusion_thresholds.py --queries-csv "
            f"{queries_csv.as_posix()} --f0c-csv {f0c_csv.as_posix()}{flag}")


def module_text(found: list[NoiseMax], queries_csv: Path, f0c_csv: Path, made_on: str,
                csv_rows_only: bool = False) -> str:
    lines = [
        '"""Fusion thresholds. GENERATED by scripts/set_fusion_thresholds.py; do not edit.',
        "",
        f"Command: {_command(queries_csv, f0c_csv, csv_rows_only)}",
        f"Made on: {made_on}",
        "Rule: threshold = THRESHOLD_MARGIN × the highest dev noise: every negative's own",
        "result (QUERIES_CSV) and every in-catalogue runner-up P1 (RUNNER_UP_CSV),",
        "invalid lines rejected. See docs/notes.md (Fusion).",
        "",
        "Set by:",
    ]
    for f in found:
        lines.append(f"- {f.prefix} {f.signal}: {f.value!r} ({f.sample} of {f.clip} -> "
                     f"{f.film}; n = {f.n}, of which {f.n_negative} negatives)")
    lines += ['"""', "", f"QUERIES_CSV = {queries_csv.as_posix()!r}",
              f"RUNNER_UP_CSV = {f0c_csv.as_posix()!r}",
              f"THRESHOLD_MARGIN = {THRESHOLD_MARGIN!r}", ""]
    for f in found:
        lines.append(f"{f.prefix}_NOISE_MAX = {f.value!r}")
        lines.append(f"{f.prefix}_{f.suffix}_THRESHOLD = {f.threshold!r}")
    return "\n".join(lines) + "\n"


def report(found: list[NoiseMax], queries_csv: Path, f0c_csv: Path, module: Path,
           left_out: int) -> str:
    lines = [f"fusion_thresholds: queries={queries_csv.as_posix()} "
             f"runner_ups={f0c_csv.as_posix()} margin={THRESHOLD_MARGIN}",
             f"manifest_rows_not_in_csv: {left_out}",
             f"thresholds[{len(found)}]{{path,signal,noise_max,threshold,set_by,n}}:"]
    lines += [f"  {f.group},{f.signal},{f.value:.6f},{f.threshold:.6f},"
              f"{f.clip}:{f.sample}->{f.film},{f.n}" for f in found]
    lines += [f"module: {module.as_posix()}", "help[1]:",
              "  Run `scripts/rescore_queries.py --csv <queries_csv>`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries-csv", type=Path, required=True)
    parser.add_argument("--f0c-csv", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    parser.add_argument("--csv-rows-only", action="store_true")
    parser.add_argument("--module", type=Path, default=MODULE_PATH)
    args = parser.parse_args(argv)
    try:
        records, left_out = read_records(args.queries_csv, args.manifest, args.csv_rows_only)
        found = all_noise_max(records, f0c.read_rows(args.f0c_csv))
    except (OSError, ValueError, KeyError, AssertionError) as error:
        print(f"error: {error}")
        print("help[2]:\n  Run `sceneit evaluate --split dev` for the queries CSV\n"
              "  Run `scripts/measure_line_signals.py --split dev --f0-csv <f0_csv>` "
              "for the F0c CSV")
        return 1
    args.module.write_text(module_text(found, args.queries_csv, args.f0c_csv,
                                       date.today().isoformat(), args.csv_rows_only))
    print(report(found, args.queries_csv, args.f0c_csv, args.module, left_out), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
