#!/usr/bin/env python3
"""Compare the decisions of two `sceneit evaluate` CSVs, clip by clip (step F3c).

Run from the project root:

    .venv/bin/python scripts/compare_decisions.py <before_csv> <after_csv>

For a change that may alter recorded values but must keep every decision
(the audio cascade, experiment 6c). No clip is queried again: both CSVs are
read with evaluate.read_queries_csv and judged with evaluate.decide /
classify, each under the thresholds that go with it (evaluate.csv_rule).

A decision, per clip and per path (audio, video, fused): eligible,
accepted, film, outcome (located, correct, several scenes, miss, wrong film,
false accept, true reject) and, for fused, the fusion branch. Printed:
- identical_decisions: clips whose decisions match on every path;
- decision_differences: every (clip, path) that does not;
- outcomes_by_distortion: per distortion and path, the right-film, right-time and
  flagged clips of both runs, with n and Wilson 95% intervals;
- audio_value_changes: every clip whose audio start, speed or confidence
  changed, with before/after values and whether step A was accepted in the
  after run (route "cascade"); changes_outside_cascade counts the others;
- cascade: per distortion, audio-queried clips and how many skipped step B;
- latency: median and p90 per path, before and after.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from sceneit import evaluate, fusion
from sceneit.audio_query import ROUTE_CASCADE

LATENCY_PERCENTILE = 90
AUDIO_VALUE_FIELDS = ("start_s", "speed", "confidence")


@dataclass(frozen=True)
class DecisionKey:
    """Everything counted about one path's verdict on one clip."""

    eligible: bool
    accepted: bool
    film: str | None
    outcome: str
    branch: str | None

    def text(self) -> str:
        parts = [self.outcome, self.film or "-"]
        if self.branch is not None:
            parts.append(self.branch)
        return "/".join(parts)


@dataclass(frozen=True)
class ValueChange:
    clip: str
    distortion: str
    route_before: str
    route_after: str
    before: tuple[float | None, ...]   # AUDIO_VALUE_FIELDS
    after: tuple[float | None, ...]

    @property
    def cascaded(self) -> bool:
        return self.route_after == ROUTE_CASCADE


def decision_key(record: evaluate.QueryRecord, path: str,
                 thresholds: fusion.Thresholds) -> DecisionKey:
    decision = evaluate.decide(record, path, thresholds)
    return DecisionKey(decision.eligible, decision.accepted,
                       decision.film if decision.accepted else None,
                       evaluate.classify(record.row, decision), decision.branch)


def _by_clip(records: list[evaluate.QueryRecord]) -> dict[str, evaluate.QueryRecord]:
    return {r.row.path.as_posix(): r for r in records}


def paired(before, after) -> list[tuple[evaluate.QueryRecord, evaluate.QueryRecord]]:
    """(before, after) per clip, sorted by path; both runs must have the same clips."""
    b, a = _by_clip(before), _by_clip(after)
    assert b.keys() == a.keys(), f"{len(b.keys() ^ a.keys())} clips in only one CSV"
    return [(b[path], a[path]) for path in sorted(b)]


def decision_differences(pairs, before: fusion.Thresholds, after: fusion.Thresholds):
    """Sorted (clip, path, before key, after key) for every differing decision."""
    keys = [(old.row.path.name, path, decision_key(old, path, before),
             decision_key(new, path, after))
            for old, new in pairs for path in evaluate.REPORT_PATHS]
    return [k for k in keys if k[2] != k[3]]


def outcome_lines(pairs, before: fusion.Thresholds, after: fusion.Thresholds) -> list[str]:
    """Right film, right time and flagged, before and after, per distortion and path."""
    rows = []
    for path in evaluate.REPORT_PATHS:
        for b, a in zip(evaluate.summarise([old for old, _ in pairs], path, before),
                        evaluate.summarise([new for _, new in pairs], path, after)):
            cells = [f"{getattr(s, name).k}/{getattr(s, name).n}="
                     f"{evaluate.format_proportion(getattr(s, name))}"
                     for name in ("recall", "located", "flagged") for s in (b, a)]
            rows.append(f"  {path},{b.distortion},{','.join(cells)}")
    return [f"outcomes_by_distortion[{len(rows)}]{{path,distortion,right_film_before,"
            "right_film_after,right_time_before,right_time_after,flagged_before,"
            "flagged_after}:"] + rows


def _route(result: evaluate.PathResult) -> str:
    return result.confirm.route if result.confirm is not None else "-"


def _audio_values(result: evaluate.PathResult) -> tuple[float | None, ...]:
    return tuple(getattr(result, name) for name in AUDIO_VALUE_FIELDS)


def audio_value_changes(pairs) -> list[ValueChange]:
    """Every clip whose recorded audio start, speed or confidence changed."""
    return [ValueChange(old.row.path.name, old.row.distortion_type, _route(old.audio),
                        _route(new.audio), _audio_values(old.audio), _audio_values(new.audio))
            for old, new in pairs if _audio_values(old.audio) != _audio_values(new.audio)]


def cascade_counts(records: list[evaluate.QueryRecord]) -> list[tuple[str, int, int]]:
    """(distortion, audio-queried clips, clips whose step B was skipped), plus "all"."""
    queried, skipped = Counter(), Counter()
    for r in records:
        if r.audio.confirm is None:
            continue
        queried[r.row.distortion_type] += 1
        skipped[r.row.distortion_type] += r.audio.confirm.route == ROUTE_CASCADE
    rows = [(d, queried[d], skipped[d]) for d in evaluate.ordered_distortions(queried)]
    rows.append((evaluate.ALL_ROWS_NAME, sum(queried.values()), sum(skipped.values())))
    return rows


def latency_stats(records: list[evaluate.QueryRecord], path: str) -> tuple[int, float, float]:
    """(n, median ms, p90 ms) over the clips the path was timed on."""
    times = [r.path(path).latency_ms for r in records if r.path(path).latency_ms is not None]
    assert times, f"no {path} latencies"
    return len(times), float(np.median(times)), float(np.percentile(times, LATENCY_PERCENTILE))


def _fmt(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def _value_pair(old: float | None, new: float | None, spec: str) -> str:
    return f"{_fmt(old, spec)}/{_fmt(new, spec)}"


def format_report(before_csv: Path, after_csv: Path, before, after,
                  rules: tuple[evaluate.CsvRule, evaluate.CsvRule]) -> str:
    """rules: (before's, after's), from evaluate.csv_rule."""
    pairs = paired(before, after)
    limits = rules[0].thresholds, rules[1].thresholds
    diffs = decision_differences(pairs, *limits)
    changes = audio_value_changes(pairs)
    lines = [f"before_csv: {before_csv.as_posix()}", f"after_csv: {after_csv.as_posix()}",
             *(f"{name}_thresholds: audio={t.audio} landscape={t.landscape} "
               f"portrait={t.portrait}" for name, t in zip(("before", "after"), limits)),
             *(f"{name}_{rule.text()}" for name, rule in zip(("before", "after"), rules)),
             f"identical_decisions: {len(pairs) - len({d[0] for d in diffs})}/{len(pairs)}",
             f"decision_differences[{len(diffs)}]{{clip,path,before,after}}:"]
    lines += [f"  {clip},{path},{old.text()},{new.text()}" for clip, path, old, new in diffs]
    lines += outcome_lines(pairs, *limits)
    lines.append(f"changes_outside_cascade: {sum(not c.cascaded for c in changes)}")
    lines.append(f"audio_value_changes[{len(changes)}]"
                 "{clip,distortion,route_before,route_after,start_s,speed,confidence}:")
    lines += [f"  {c.clip},{c.distortion},{c.route_before},{c.route_after},"
              f"{_value_pair(c.before[0], c.after[0], '.3f')},"
              f"{_value_pair(c.before[1], c.after[1], '.5f')},"
              f"{_value_pair(c.before[2], c.after[2], '.6f')}" for c in changes]
    counts = cascade_counts(after)
    lines.append(f"cascade[{len(counts)}]{{distortion,audio_queried,skipped_step_b}}:")
    lines += [f"  {d},{n},{k}" for d, n, k in counts]
    lines.append(f"latency[{len(evaluate.PATHS)}]{{path,n,before_median_ms,before_p90_ms,"
                 "after_median_ms,after_p90_ms}:")
    for path in evaluate.PATHS:
        n, b_med, b_p90 = latency_stats(before, path)
        _, a_med, a_p90 = latency_stats(after, path)
        lines.append(f"  {path},{n},{b_med:.1f},{b_p90:.1f},{a_med:.1f},{a_p90:.1f}")
    lines += ["help[1]:", "  Run `sceneit evaluate --split dev --seed 1234`"]
    return "\n".join(lines) + "\n"


def load(csv_path: Path, rows, film_audio) -> list[evaluate.QueryRecord]:
    return evaluate.read_queries_csv(csv_path, rows, film_audio)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before_csv", type=Path)
    parser.add_argument("after_csv", type=Path)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    args = parser.parse_args()
    try:
        rows = evaluate.load_manifest(args.manifest, args.split)
        film_audio = evaluate.source_has_audio(row.film_id for row in rows)
        before = load(args.before_csv, rows, film_audio)
        after = load(args.after_csv, rows, film_audio)
        report = format_report(args.before_csv, args.after_csv, before, after,
                               (evaluate.csv_rule(args.before_csv),
                                evaluate.csv_rule(args.after_csv)))
    except (OSError, AssertionError, KeyError, ValueError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Compare two per-query CSVs from `sceneit evaluate` on the same split")
        return 1
    print(report, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
