#!/usr/bin/env python3
"""The real-world evaluation report (task RW-4), from one `sceneit evaluate` CSV.

Run from the project root, after `sceneit evaluate --split realworld --sealed`:

    .venv/bin/python scripts/realworld_report.py <queries_csv> --split realworld

Written and committed with the pre-registration, before any real-world clip
was queried, and run on dev first (--split dev), so the analysis cannot be
shaped by real-world numbers. Reads the CSV and the manifest only; no clip is
queried or opened. Judged by the thresholds that go with the CSV
(evaluate.csv_rule), printed as `judged_by`.

"Rule off" is the same CSV judged with the two-film-images rule switched off
(evaluate.without_film_images): what the code before experiment 7 decides on
the same query results, so no second run is needed.

Printed:
- film recall and located recall per recipe, per content and per film or
  negative group: audio, video and fused, each k/n with a Wilson 95% interval;
- wrong films per film;
- rule on vs off per recipe and content (video and fused: recall, wrong
  films, false accepts), then every clip whose decision changes, marked cost
  (a right answer the rule loses) or caught (a failure the rule prevents);
- every failure, rule on and off, with both paths' answers; every fused miss;
- false accepts per negative group (the felix_cat episodes as one) and path;
- fusion branches, rule on and off; latency median and p90.
On dev (--split dev) recipes are distortion types and there is no content.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import milestone_report as mr  # noqa: E402  (sibling scripts)
import realworld_plan as rp  # noqa: E402
from compare_decisions import decision_key  # noqa: E402

from sceneit import evaluate, fusion, realworld  # noqa: E402

SPLITS = (realworld.SPLIT, "dev")
ALL = mr.ALL_FILMS
RULE_PATHS = (evaluate.VIDEO, evaluate.FUSED)   # the rule never touches audio

COST, CAUGHT, OTHER = "cost", "caught", "other"
RIGHT = evaluate.RIGHT_FILM
FAILED = (evaluate.WRONG_FILM, evaluate.FALSE_ACCEPT)

Key = Callable[[evaluate.QueryRecord], str]


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------


def recipe_of(record: evaluate.QueryRecord) -> str:
    return record.row.distortion_type


def source_of(record: evaluate.QueryRecord) -> str:
    """The clip's film, or its negative group: three Felix episodes are one source."""
    return rp.GROUP_OF.get(record.row.film_id, record.row.film_id)


def content_key(manifest: Path) -> Key:
    """The manifest's content label of each real-world clip."""
    content = {row.path.as_posix(): row.content
               for row in realworld.load_realworld_manifest(manifest)}
    return lambda record: content[record.row.path.as_posix()]


def group_keys(split: str, manifest: Path) -> dict[str, Key]:
    """Name -> key, in report order: recipe, content (real-world only), film."""
    keys = {"recipe": recipe_of}
    if split == realworld.SPLIT:
        keys["content"] = content_key(manifest)
    keys["film"] = source_of
    return keys


def group_names(records, key: Key, positives_only: bool = False) -> list[str]:
    chosen = [r for r in records if r.row.in_catalogue or not positives_only]
    return evaluate.ordered_distortions(key(r) for r in chosen)


def members(records, key: Key, group: str) -> list[evaluate.QueryRecord]:
    return [r for r in records if group == ALL or key(r) == group]


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def cell(proportion: evaluate.Proportion) -> str:
    """'5/7=0.714[0.359-0.918]'; '0/0=n/a' when the path never saw a clip."""
    return f"{proportion.k}/{proportion.n}={evaluate.format_proportion(proportion)}"


def path_table(table: str, by: str, records, key: Key, measure: str,
               thresholds) -> list[str]:
    """One row per group with positives, then all; one column per path.
    measure: a DistortionSummary proportion (recall, located, wrong_film)."""
    rows = []
    for group in group_names(records, key, positives_only=True) + [ALL]:
        chosen = members(records, key, group)
        cells = [cell(getattr(evaluate.summarise_group(group, chosen, path, thresholds), measure))
                 for path in evaluate.REPORT_PATHS]
        rows.append(f"  {group},{','.join(cells)}")
    columns = ",".join(evaluate.REPORT_PATHS)
    return [f"{table}_by_{by}[{len(rows)}]{{{by},{columns}}}:"] + rows


def rule_table(by: str, on, off, key: Key, thresholds) -> list[str]:
    """Video and fused per group, rule on then off: recall, wrong films, false accepts."""
    rows = []
    for group in group_names(on, key) + [ALL]:
        for path in RULE_PATHS:
            on_s, off_s = (evaluate.summarise_group(group, members(run, key, group), path,
                                                    thresholds) for run in (on, off))
            cells = [cell(s.recall) for s in (on_s, off_s)]
            cells += [f"{s.wrong_film.k}/{s.wrong_film.n}" for s in (on_s, off_s)]
            cells += [f"{s.false_accept.k}/{s.false_accept.n}" for s in (on_s, off_s)]
            rows.append(f"  {group},{path},{','.join(cells)}")
    return ([f"rule_by_{by}[{len(rows)}]{{{by},path,recall_on,recall_off,wrong_film_on,"
             "wrong_film_off,false_accept_on,false_accept_off}:"] + rows)


def change_kind(on_outcome: str, off_outcome: str) -> str:
    """cost: rule off was right and rule on is not; caught: rule off failed and
    rule on does not; other: anything else (e.g. only the fused branch moves)."""
    if off_outcome in RIGHT and on_outcome not in RIGHT:
        return COST
    if off_outcome in FAILED and on_outcome not in FAILED:
        return CAUGHT
    return OTHER


def rule_changes(on, off, thresholds) -> list[tuple[str, str, str, str,
                                                              evaluate.QueryRecord]]:
    """(kind, path, on text, off text, record) for every decision the rule changes."""
    found = []
    for r_on, r_off in zip(on, off):
        assert r_on.row == r_off.row, "rule on and off must list the same clips"
        for path in evaluate.REPORT_PATHS:
            key_on, key_off = decision_key(r_on, path, thresholds), decision_key(r_off, path,
                                                                                thresholds)
            if key_on != key_off:
                found.append((change_kind(key_on.outcome, key_off.outcome), path,
                              key_on.text(), key_off.text(), r_on))
    return found


def _value(value, spec: str = "") -> str:
    return "-" if value is None else format(value, spec)


def change_lines(on, off, thresholds) -> list[str]:
    found = rule_changes(on, off, thresholds)
    lines = [f"rule_changes[{len(found)}]{{kind,path,clip,on,off,film_images,other_films}}:"]
    lines += [f"  {kind},{path},{r.row.path.name},{text_on},{text_off},"
              f"{_value(r.video.film_images)},{_value(r.video.other_films, '.4f')}"
              for kind, path, text_on, text_off, r in found]
    for kind in (COST, CAUGHT, OTHER):
        per_path = [sum(1 for k, p, *_ in found if k == kind and p == path)
                    for path in evaluate.REPORT_PATHS]
        lines.append(f"rule_{kind}: " + " ".join(
            f"{path}={n}" for path, n in zip(evaluate.REPORT_PATHS, per_path)))
    return lines


def miss_lines(records, thresholds) -> list[str]:
    """Every positive the fused answer misses, with both paths' answers."""
    missed = [r for r in records if evaluate.classify(
        r.row, evaluate.decide(r, evaluate.FUSED, thresholds)) == evaluate.MISS]
    lines = [f"fused_misses[{len(missed)}]{{clip,true_film,recipe,audio,video,"
             "film_images,branch}:"]
    for r in missed:
        audio = evaluate.path_answer(r, evaluate.AUDIO, thresholds)
        video = evaluate.path_answer(r, evaluate.VIDEO, thresholds)
        lines.append(f"  {r.row.path.name},{r.row.film_id},{recipe_of(r)},"
                     f"{mr.answer_text(audio)},{mr.answer_text(video)},"
                     f"{_value(r.video.film_images)},"
                     f"{evaluate.fused_answer(r, thresholds).branch}")
    return lines


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def header_lines(queries_csv: Path, split: str, records, rule: evaluate.CsvRule) -> list[str]:
    thresholds = rule.thresholds
    positives = sum(r.row.in_catalogue for r in records)
    return [f"realworld_report: {queries_csv.as_posix()} split={split} "
            f"queries={len(records)} positives={positives} "
            f"negatives={len(records) - positives}",
            f"thresholds: audio={thresholds.audio} landscape={thresholds.landscape} "
            f"portrait={thresholds.portrait} min_film_images={fusion.MIN_FILM_IMAGES}",
            rule.text(),
            "rule_off: the same CSV with film images ignored (evaluate.without_film_images)"]


def format_report(queries_csv: Path, split: str, records, keys: dict[str, Key],
                  rule: evaluate.CsvRule) -> str:
    thresholds = rule.thresholds
    off = evaluate.without_film_images(records)
    lines = header_lines(queries_csv, split, records, rule)
    for by, key in keys.items():
        lines += path_table("recall", by, records, key, "recall", thresholds)
        lines += path_table("located", by, records, key, "located", thresholds)
    lines += path_table("wrong_film", "film", records, source_of, "wrong_film", thresholds)
    for by, key in keys.items():
        if by != "film":
            lines += rule_table(by, records, off, key, thresholds)
    lines += change_lines(records, off, thresholds)
    lines += mr.failure_lines(records, thresholds)
    lines += mr.failure_lines(off, thresholds, name="failures_rule_off")
    lines += miss_lines(records, thresholds)
    lines += mr.negative_lines(records, thresholds, key=source_of)
    lines += mr.branch_lines(records, thresholds)
    lines += mr.branch_lines(off, thresholds, name="fusion_branches_rule_off")
    lines += mr.latency_lines(records)
    lines += ["help[1]:",
              "  Run `scripts/realworld_report.py <queries_csv> --split <realworld|dev>`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries_csv", type=Path)
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--manifest", type=Path, default=None,
                        help="(default: the split's manifest)")
    args = parser.parse_args(argv)
    manifest = args.manifest or evaluate.default_manifest(args.split)
    try:
        records = mr.load(args.queries_csv, manifest, args.split)
        report = format_report(args.queries_csv, args.split, records,
                               group_keys(args.split, manifest),
                               evaluate.csv_rule(args.queries_csv))
    except (OSError, AssertionError, KeyError, ValueError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Pass a per-query CSV from `sceneit evaluate` and its --split")
        return 1
    print(report, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
