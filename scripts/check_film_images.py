#!/usr/bin/env python3
"""Experiment 7 checks on a saved dev evaluate CSV (nothing is queried again).

Run from the project root:

    .venv/bin/python scripts/check_film_images.py --queries-csv <dev_queries_csv> \\
        --signals-csv reports/2026-11-30_0128_portrait_signals.csv

- identity: video_film_images of every portrait clip against Task 1b-measure's
  film_frame_clusters of the same clip's P0 (blank on both sides without a film);
- rejected_by_rule: portrait answers that clear everything but the two-film-images
  rule (fusion.enough_film_images);
- landscape: film_images of every landscape answer, right (true film, start within
  START_TOLERANCE_S) and wrong, whatever its score. Information only: the rule is
  not applied to landscape.

Inputs named *test* are refused. So is a queries CSV from task MS-2 on: Task
1b-measure counted the images of one line, and those CSVs count all lines.
"""
from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portrait_wrong_film_report as pw  # noqa: E402  (sibling script)

from sceneit import evaluate, fusion  # noqa: E402

P0 = "P0"
RIGHT = "right"
WRONG_PLACE = "wrong_place"
WRONG_FILM = "wrong_film"
NEGATIVE = "negative"
WRONG = "wrong_pooled"
GROUPS = (RIGHT, WRONG_PLACE, WRONG_FILM, NEGATIVE)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def stem(row: dict[str, str]) -> str:
    return Path(row["path"]).stem


def portrait_rows(rows, portrait: bool) -> list[dict[str, str]]:
    wanted = "true" if portrait else "false"
    return [r for r in rows if r["portrait"] == wanted]


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


def identity(rows, signals) -> list[tuple[str, str, str]]:
    """(clip, video_film_images, film_frame_clusters) of every portrait clip."""
    clusters = {s["clip"]: s["film_frame_clusters"] for s in signals if s["pass"] == P0}
    portrait = portrait_rows(rows, True)
    assert {stem(r) for r in portrait} == set(clusters), "the CSVs name different portrait clips"
    return [(stem(r), r[evaluate.FILM_IMAGES_CSV_COLUMN], clusters[stem(r)])
            for r in sorted(portrait, key=stem)]


def identity_lines(compared) -> list[str]:
    bad = [c for c in compared if c[1] != c[2]]
    named = sum(1 for _, _, clusters in compared if clusters != "")
    same_named = sum(1 for _, live, clusters in compared if clusters != "" and live == clusters)
    return [f"identity: {len(compared) - len(bad)}/{len(compared)} portrait clips "
            f"({same_named}/{named} with a film)"] + [
        f"identity_mismatch: {clip} film_images={live} clusters={clusters}"
        for clip, live, clusters in bad]


# ---------------------------------------------------------------------------
# Rejected answers
# ---------------------------------------------------------------------------


def video_answer(row, thresholds: fusion.Thresholds) -> fusion.PathAnswer:
    def number(column, parse=float):
        return parse(row[column]) if row[column] else None
    valid = row["video_line_valid"]
    return fusion.video_answer(
        row["video_film"] or None, number("video_start_s"), number("video_confidence"),
        number("video_other_films"), number(evaluate.FILM_IMAGES_CSV_COLUMN, int),
        valid == "true" if valid else None, row["portrait"] == "true", thresholds)


def rejected_by_rule(rows, thresholds: fusion.Thresholds) -> list[dict[str, str]]:
    """Answers that would clear if only the film-image rule were left out."""
    answers = [(r, video_answer(r, thresholds)) for r in rows]
    return [r for r, a in answers if not a.images_ok and replace(a, images_ok=True).clears()]


# ---------------------------------------------------------------------------
# Landscape
# ---------------------------------------------------------------------------


def group(row) -> str:
    """The outcome of a row that names a film, whatever its score."""
    if row["in_catalogue"] != "true":
        return NEGATIVE
    if row["video_film"] != row["film_id"]:
        return WRONG_FILM
    error = abs(float(row["video_start_s"]) - float(row["true_start"]))
    return RIGHT if error <= evaluate.START_TOLERANCE_S else WRONG_PLACE


def landscape_lines(rows) -> list[str]:
    values: dict[str, list[int]] = {g: [] for g in GROUPS}
    for r in portrait_rows(rows, False):
        if r["video_film"]:
            values[group(r)].append(int(r[evaluate.FILM_IMAGES_CSV_COLUMN]))
    values[WRONG] = [v for g in GROUPS if g != RIGHT for v in values[g]]
    cells = []
    for name, found in values.items():
        few = evaluate.Proportion(sum(v < fusion.MIN_FILM_IMAGES for v in found), len(found))
        cells.append(f"{name},{pw.distribution(found).cells()},{few.k}/{few.n},"
                     f"{evaluate.format_proportion(few)}")
    return pw.table("landscape", "group,n,min,median,max,below_min_images,below_ci", cells)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def format_report(rows, signals, thresholds: fusion.Thresholds) -> str:
    rejected = [f"{stem(r)},{r['film_id']},{r['video_film']},{r['video_other_films']},"
                f"{r[evaluate.FILM_IMAGES_CSV_COLUMN]}"
                for r in sorted(rejected_by_rule(rows, thresholds), key=stem)]
    return "\n".join([
        f"film_images: queries={len(rows)} portrait={len(portrait_rows(rows, True))} "
        f"min_film_images={fusion.MIN_FILM_IMAGES}",
        evaluate.ONE_LINE_RULE.text(),
        *identity_lines(identity(rows, signals)),
        *pw.table("rejected_by_rule", "clip,true_film,film,other_films,film_images", rejected),
        *landscape_lines(rows),
        "help[1]:",
        "  Run `sceneit evaluate --split dev --seed 1234`",
    ]) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queries-csv", type=Path, required=True)
    parser.add_argument("--signals-csv", type=Path, required=True)
    args = parser.parse_args(argv)
    fix = ("Run `scripts/check_film_images.py --queries-csv <dev_queries_csv> "
           "--signals-csv <portrait_signals_csv>`")
    for path in (args.queries_csv, args.signals_csv):
        if pw.refused(path):
            return pw.error(f"{path} looks like a test-split file; the test split is spent", fix)
    try:
        rule = evaluate.csv_rule(args.queries_csv, only=evaluate.ONE_LINE_RULE)
        print(format_report(read_csv(args.queries_csv), read_csv(args.signals_csv),
                            rule.thresholds), end="")
    except (OSError, KeyError, ValueError, AssertionError) as problem:
        return pw.error(str(problem), fix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
