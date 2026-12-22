#!/usr/bin/env python3
"""Experiment 5 (step B1b): what the speed confirm pass changed on the audio path.

Run from the project root:

    .venv/bin/python scripts/speed_confirm_report.py <before_csv> <after_csv> [--split dev]

Both are `sceneit evaluate` per-query CSVs: before = step A only (B1b-prep),
after = with the confirm pass (it has the audio_route... columns). It prints
what the evaluate report does not:
- the lowest audio confidence of a correct-film match per distortion;
- every clip whose audio result (film, start or speed) changed, with its
  outcome before and after;
- B wins per distortion, and the refine: ran, kept, helped;
- close calls: clips where B won, or lost to A by less than CLOSE_CALL_RATIO,
  with A's and B's tight inliers and hash counts side by side (the passes
  have different hash counts, so their ratios are not like for like).

Outcomes use evaluate.classify with the audio path's acceptance (sceneit.fusion),
each CSV judged by its own rule (evaluate.csv_rule). No clip is queried or opened.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from sceneit import evaluate
from sceneit.audio_query import REFINE_KEPT, REFINE_NONE, ROUTE_B
from sceneit import fusion
from sceneit.index import CONFIDENCE_THRESHOLD

# B loses to A "closely" when its confidence is at least this share of A's. Set by the task.
CLOSE_CALL_RATIO = 0.8


def outcome(record: evaluate.QueryRecord, thresholds: fusion.Thresholds) -> str:
    return evaluate.classify(record.row, evaluate.decide(record, evaluate.AUDIO, thresholds))


def changed(before: evaluate.PathResult, after: evaluate.PathResult) -> bool:
    """The audio film, start or speed differs (as the CSV prints them)."""
    def key(r):
        return (r.film, None if r.start_s is None else round(r.start_s, 3),
                None if r.speed is None else round(r.speed, 5))
    return key(before) != key(after)


def speed_error(speed: float | None, true_speed: float) -> float | None:
    return None if speed is None else abs(speed / true_speed - 1)


def refine_helped(record: evaluate.QueryRecord) -> bool:
    """The kept refine became the result and moved it closer to the truth:
    the clip became located, or its speed error fell."""
    info = record.audio.confirm
    if info is None or info.refine != REFINE_KEPT or info.route != ROUTE_B:
        return False
    if not record.row.in_catalogue or record.audio.film != record.row.film_id:
        return False
    tolerance = evaluate.START_TOLERANCE_S
    located_now = abs(record.audio.start_s - record.row.true_start_s) <= tolerance
    located_before = abs(info.unrefined_start_s - record.row.true_start_s) <= tolerance
    true_speed = evaluate.true_speed(record.row.distortion_type)
    return (located_now and not located_before) or \
        speed_error(record.audio.speed, true_speed) < speed_error(info.unrefined_speed, true_speed)


def is_close_call(info) -> bool:
    if info is None or info.b_confidence is None:
        return False
    if info.route == ROUTE_B:
        return True
    return info.b_confidence >= CLOSE_CALL_RATIO * info.a_confidence


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def _fmt(value, spec="") -> str:
    return "" if value is None else format(value, spec)


def lowest_correct_lines(before, after) -> list[str]:
    kinds = evaluate.ordered_distortions({r.row.distortion_type for r in after})
    lines = [f"lowest_correct_confidence[{len(kinds)}]{{distortion,n_before,before,n_after,after}}:"]
    for kind in kinds:
        cells = []
        for records in (before, after):
            values = [r.audio.confidence for r in records
                      if r.row.distortion_type == kind and r.row.in_catalogue
                      and r.audio.eligible and r.audio.film == r.row.film_id]
            cells += [str(len(values)), f"{min(values):.4f}" if values else evaluate.NOT_AVAILABLE]
        lines.append(f"  {kind},{','.join(cells)}")
    return lines


def changed_lines(pairs, before: evaluate.CsvRule, after: evaluate.CsvRule) -> list[str]:
    rows = [(b, a) for b, a in pairs if changed(b.audio, a.audio)]
    lines = [f"changed[{len(rows)}]{{path,distortion,before,after,"
             "film,start_s,speed,confidence,route,search_rank,refine}:"]
    for b, a in rows:
        info = a.audio.confirm
        lines.append(
            f"  {a.row.path.name},{a.row.distortion_type},{outcome(b, before.thresholds)},"
            f"{outcome(a, after.thresholds)},"
            f"{_fmt(a.audio.film)},{_fmt(a.audio.start_s, '.3f')},{_fmt(a.audio.speed, '.5f')},"
            f"{_fmt(a.audio.confidence, '.4f')},{info.route if info else ''},"
            f"{_fmt(info.search_rank) if info else ''},{info.refine if info else ''}")
    return lines


def route_lines(after) -> list[str]:
    kinds = evaluate.ordered_distortions({r.row.distortion_type for r in after})
    lines = [f"route_b[{len(kinds)}]{{distortion,n,b_wins,refine_ran,refine_kept,refine_helped}}:"]
    for kind in kinds:
        group = [r for r in after if r.row.distortion_type == kind and r.audio.confirm]
        infos = [r.audio.confirm for r in group]
        lines.append(
            f"  {kind},{len(group)},{sum(i.route == ROUTE_B for i in infos)},"
            f"{sum(i.refine != REFINE_NONE for i in infos)},"
            f"{sum(i.refine == REFINE_KEPT for i in infos)},"
            f"{sum(refine_helped(r) for r in group)}")
    return lines


def close_call_lines(after) -> list[str]:
    rows = [r for r in after if is_close_call(r.audio.confirm)]
    lines = [f"close_calls[{len(rows)}]{{path,distortion,route,a_tight,a_hashes,a_conf,"
             "b_tight,b_hashes,b_conf,b_film,b_speed}:"]
    for r in rows:
        i = r.audio.confirm
        lines.append(
            f"  {r.row.path.name},{r.row.distortion_type},{i.route},{i.a_tight_inliers},"
            f"{i.a_query_hashes},{i.a_confidence:.4f},{i.b_tight_inliers},{i.b_query_hashes},"
            f"{i.b_confidence:.4f},{i.b_film},{i.b_speed:.5f}")
    return lines


def report(before_csv: Path, after_csv: Path, rows) -> str:
    rules = evaluate.csv_rule(before_csv), evaluate.csv_rule(after_csv)
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    before = evaluate.read_queries_csv(before_csv, rows, film_audio)
    after = evaluate.read_queries_csv(after_csv, rows, film_audio)
    by_path = {r.row.path: r for r in before}
    pairs = [(by_path[a.row.path], a) for a in after]
    assert all(a.audio.confirm is not None for a in after if a.audio.confidence is not None), \
        "after_csv has no confirm columns: run it with the B1b audio query"
    lines = [f"before_csv: {before_csv.as_posix()}", f"after_csv: {after_csv.as_posix()}",
             *(f"{name}_{rule.text()}" for name, rule in zip(("before", "after"), rules)),
             f"threshold: {CONFIDENCE_THRESHOLD}", f"queries: {len(after)}"]
    lines += lowest_correct_lines(before, after) + changed_lines(pairs, *rules)
    lines += route_lines(after) + close_call_lines(after)
    lines += ["help[1]:", "  Run `.venv/bin/python scripts/speed_confirm_report.py <before_csv> <after_csv>`"]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before_csv", type=Path)
    parser.add_argument("after_csv", type=Path)
    parser.add_argument("--split", default="dev", choices=["dev"])
    parser.add_argument("--manifest", default=evaluate.MANIFEST_PATH, type=Path)
    args = parser.parse_args()
    rows = evaluate.load_manifest(args.manifest, args.split)
    print(report(args.before_csv, args.after_csv, rows), end="")


if __name__ == "__main__":
    main()
