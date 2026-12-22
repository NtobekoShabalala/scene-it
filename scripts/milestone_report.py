#!/usr/bin/env python3
"""The milestone analysis of one `sceneit evaluate` CSV (Milestone 1).

Run from the project root:

    .venv/bin/python scripts/milestone_report.py <queries_csv> --split <dev|test> [--compare <dev_csv>]

Fixed before the test split was queried, and run on dev first, so the
analysis cannot be shaped by test numbers. Reads CSVs and the manifest only;
no clip is queried or opened. Each CSV is judged by the thresholds that go with
it (evaluate.csv_rule), printed as `judged_by`.

Printed:
- failures: every false accept and wrong film, per path and fused, with
  both paths' answer (film, start, judged score, line validity);
- false accepts per negative film and path, counted per clip and per
  segment. A segment is one source window (film, true start); it counts as
  a false accept when any of its versions is accepted. Versions of one
  segment are not independent, so the per-segment interval is the honest one;
- the highest judged score per negative film and path (landscape and
  portrait video apart, as the thresholds are);
- fusion branch counts;
- latency median and p90 per path, and audio by route (cascade, step B ran,
  not queried);
- with --compare: recall per distortion, audio / video / fused, for the
  compare CSV (dev) and this CSV side by side, with n and Wilson 95% intervals.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from compare_decisions import latency_stats
from negative_breakdown import PATH_GROUPS, highest_score

from sceneit import evaluate, fusion
from sceneit.audio_query import ROUTE_A, ROUTE_B, ROUTE_CASCADE

ALL_FILMS = "all"
COMPARE_SPLIT = "dev"

# Audio route groups for latency: step B skipped, step B ran, never queried
# (no audio track or no hashes, so no confirm info).
ROUTE_GROUPS = (
    ("cascade", (ROUTE_CASCADE,)),
    ("step_b_ran", (ROUTE_A, ROUTE_B)),
    ("not_queried", (None,)),
)

# The negative groups: (name, path, portrait filter), video split by
# orientation, plus fused over every clip.
FA_GROUPS = PATH_GROUPS + (("fused", evaluate.FUSED, None),)


def segment_of(record: evaluate.QueryRecord) -> tuple[str, float]:
    """The source window a clip was cut from; every version shares it."""
    return record.row.film_id, record.row.true_start_s


def answer_text(answer: fusion.PathAnswer) -> str:
    """'film@start/score/valid', or '-' when the path named no film."""
    if answer.film is None:
        return "-"
    score = "-" if answer.score is None else f"{answer.score:.4f}"
    valid = {True: "valid", False: "invalid", None: "-"}[answer.line_valid]
    return f"{answer.film}@{answer.start_s:.1f}/{score}/{valid}"


def failures(records, thresholds) -> list[tuple[str, str, evaluate.QueryRecord]]:
    """(outcome, path, record) for every false accept and wrong film, in path order."""
    found = []
    for path in evaluate.REPORT_PATHS:
        for r in records:
            outcome = evaluate.classify(r.row, evaluate.decide(r, path, thresholds))
            if outcome in (evaluate.FALSE_ACCEPT, evaluate.WRONG_FILM):
                found.append((outcome, path, r))
    return found


def failure_lines(records, thresholds, name="failures") -> list[str]:
    found = failures(records, thresholds)
    lines = [f"{name}[{len(found)}]{{outcome,path,clip,true_film,audio,video,branch}}:"]
    for outcome, path, r in found:
        audio = evaluate.path_answer(r, evaluate.AUDIO, thresholds)
        video = evaluate.path_answer(r, evaluate.VIDEO, thresholds)
        branch = evaluate.fused_answer(r, thresholds).branch
        lines.append(f"  {outcome},{path},{r.row.path.name},{r.row.film_id},"
                     f"{answer_text(audio)},{answer_text(video)},{branch}")
    return lines


def _in_group(record: evaluate.QueryRecord, path: str, portrait: bool | None) -> bool:
    eligible = path == evaluate.FUSED or record.path(path).eligible
    return eligible and (portrait is None or record.portrait is portrait)


def false_accept_counts(records, path: str, portrait: bool | None,
                        thresholds) -> tuple[evaluate.Proportion, evaluate.Proportion]:
    """(per clip, per segment) false accepts among the negatives the path tested."""
    tested = [r for r in records if not r.row.in_catalogue and _in_group(r, path, portrait)]
    accepted = [evaluate.decide(r, path, thresholds).accepted for r in tested]
    segments = {segment_of(r) for r in tested}
    bad_segments = {segment_of(r) for r, a in zip(tested, accepted) if a}
    return (evaluate.Proportion(sum(accepted), len(tested)),
            evaluate.Proportion(len(bad_segments), len(segments)))


def film_of(record: evaluate.QueryRecord) -> str:
    return record.row.film_id


def _films(records, key=film_of) -> list[str]:
    return sorted({key(r) for r in records if not r.row.in_catalogue}) + [ALL_FILMS]


def _score_text(value: float | None) -> str:
    return "-" if value is None else f"{value:.4f}"


def negative_lines(records, thresholds, key=film_of) -> list[str]:
    """Per negative film and group: clip and segment false accepts, highest score.

    key: what a record is grouped by (default its film; the real-world report
    passes the negative group, so three Felix episodes count as one source).
    """
    rows = []
    for film in _films(records, key):
        chosen = [r for r in records if film == ALL_FILMS or key(r) == film]
        for name, path, portrait in FA_GROUPS:
            per_clip, per_segment = false_accept_counts(chosen, path, portrait, thresholds)
            negatives = [r for r in chosen
                         if not r.row.in_catalogue and _in_group(r, path, portrait)]
            top = None if path == evaluate.FUSED else highest_score(negatives, path)
            rows.append(f"  {film},{name},{per_clip.k}/{per_clip.n},"
                        f"{evaluate.format_proportion(per_clip)},"
                        f"{per_segment.k}/{per_segment.n},"
                        f"{evaluate.format_proportion(per_segment)},{_score_text(top)}")
    header = (f"negatives[{len(rows)}]{{film,group,fa_clips,fa_clips_ci,"
              "fa_segments,fa_segments_ci,max_score}:")
    return [header] + rows


def branch_lines(records, thresholds, name="fusion_branches") -> list[str]:
    counts = Counter(evaluate.fused_answer(r, thresholds).branch for r in records)
    lines = [f"{name}[{len(fusion.BRANCHES)}]{{branch,positives,negatives}}:"]
    for branch in fusion.BRANCHES:
        pos = sum(1 for r in records if r.row.in_catalogue
                  and evaluate.fused_answer(r, thresholds).branch == branch)
        lines.append(f"  {branch},{pos},{counts[branch] - pos}")
    return lines


def _route(record: evaluate.QueryRecord) -> str | None:
    confirm = record.audio.confirm
    return None if confirm is None else confirm.route


def latency_lines(records) -> list[str]:
    """Median and p90 ms per path, and audio per route group (empty groups left out)."""
    groups = [(path, path, records) for path in evaluate.PATHS]
    groups += [(evaluate.AUDIO, name, [r for r in records if _route(r) in routes])
               for name, routes in ROUTE_GROUPS]
    rows = []
    for path, name, chosen in groups:
        if not any(r.path(path).latency_ms is not None for r in chosen):
            continue
        n, median, p90 = latency_stats(chosen, path)
        rows.append(f"  {path},{name},{n},{median:.1f},{p90:.1f}")
    return [f"latency[{len(rows)}]{{path,group,n,median_ms,p90_ms}}:"] + rows


def _recall_cells(summaries) -> list[str]:
    return [f"{s.recall.n},{evaluate.format_proportion(s.recall)}" for s in summaries]


def compare_lines(before, after, thresholds, before_thresholds) -> list[str]:
    """Recall per distortion and path: the compare CSV, then this CSV."""
    by_run = [[evaluate.summarise(run, path, limits) for path in evaluate.REPORT_PATHS]
              for run, limits in ((before, before_thresholds), (after, thresholds))]
    names = [s.distortion for s in by_run[0][0]]
    assert names == [s.distortion for s in by_run[1][0]], "distortion types differ"
    columns = ",".join(f"{run}_{path}_n,{run}_{path}"
                       for run in ("dev", "this") for path in evaluate.REPORT_PATHS)
    lines = [f"recall_compare[{len(names)}]{{distortion,{columns}}}:"]
    for i, name in enumerate(names):
        cells = [cell for run in by_run for summaries in run
                 for cell in _recall_cells([summaries[i]])]
        lines.append(f"  {name},{','.join(cells)}")
    return lines


def format_report(queries_csv: Path, split: str, records, rule: evaluate.CsvRule,
                  compare_csv: Path | None = None, compare_records=None,
                  compare_rule: evaluate.CsvRule | None = None) -> str:
    thresholds = rule.thresholds
    positives = sum(r.row.in_catalogue for r in records)
    lines = [f"milestone_report: {queries_csv.as_posix()} split={split} queries={len(records)} "
             f"positives={positives} negatives={len(records) - positives}",
             f"thresholds: audio={thresholds.audio} landscape={thresholds.landscape} "
             f"portrait={thresholds.portrait}", rule.text()]
    lines += failure_lines(records, thresholds)
    lines += negative_lines(records, thresholds)
    lines += branch_lines(records, thresholds)
    lines += latency_lines(records)
    if compare_records is not None:
        lines.append(f"compare_csv: {compare_csv.as_posix()}")
        lines.append(f"compare_{compare_rule.text()}")
        lines += compare_lines(compare_records, records, thresholds, compare_rule.thresholds)
    lines += ["help[1]:",
              "  Run `scripts/milestone_report.py <queries_csv> --split <split> "
              "--compare <dev_csv>`"]
    return "\n".join(lines) + "\n"


def load(csv_path: Path, manifest: Path, split: str) -> list[evaluate.QueryRecord]:
    rows = evaluate.load_split(manifest, split)
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    return evaluate.read_queries_csv(csv_path, rows, film_audio)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("--split", required=True, choices=["dev", "test"])
    parser.add_argument("--compare", type=Path, default=None,
                        help="a dev queries CSV to compare recall against")
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    args = parser.parse_args()
    try:
        records = load(args.queries_csv, args.manifest, args.split)
        compare = load(args.compare, args.manifest, COMPARE_SPLIT) if args.compare else None
        report = format_report(args.queries_csv, args.split, records,
                               evaluate.csv_rule(args.queries_csv), args.compare, compare,
                               evaluate.csv_rule(args.compare) if args.compare else None)
    except (OSError, AssertionError, KeyError, ValueError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Pass a per-query CSV from `sceneit evaluate` and its --split")
        return 1
    print(report, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
