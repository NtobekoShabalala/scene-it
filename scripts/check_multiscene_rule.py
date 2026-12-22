#!/usr/bin/env python3
"""Task MS-2 check: the matcher decides what MS-1's proposed rule decides.

Run from the project root:

    caffeinate -i .venv/bin/python scripts/check_multiscene_rule.py \\
        --multiscene reports/2026-12-22_0912_ms1_multiscene \\
        --dev reports/2026-12-22_ms1_dev_part{1,2,3,4,5,6}

Every dev clip and every practice clip goes through evaluate.run_query, the code
`sceneit evaluate` runs, over a few processes. The results are saved as two queries
CSVs (times in them are of a busy machine: do not quote them). Then, per clip, the
film, the start and the "several scenes" flag are compared with MS-1's own rule
(multiscene_pooling, kept as it was) on MS-1's saved lines, at the thresholds in use.

--from-csv <dev_csv> <practice_csv> compares two saved CSVs and queries nothing.
Only dev and practice clips are read: never test or real-world ones.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_multiscene as ms  # noqa: E402  (sibling scripts)
import multiscene_manifest as mm  # noqa: E402
import multiscene_pooling as mp  # noqa: E402
import multiscene_report as msr  # noqa: E402
from realworld_plan import table  # noqa: E402

from sceneit import evaluate, fusion, query  # noqa: E402
from sceneit.index import open_db  # noqa: E402
from sceneit.scenes import MIN_SCENE_FRAMES  # noqa: E402
from sceneit.video_index import open_video_db  # noqa: E402

SPLIT = mm.SPLIT
PRACTICE = "multiscene"
WORKERS = 3          # processes: 8 GB machine
PROGRESS_CLIPS = 100
# Starts closer than this are the same start: the queries CSV keeps 3 decimals.
SAME_START_S = 0.001

GROUPS = (("edits", lambda d: msr.is_one_film(d) and msr.is_edit(d)),
          ("single_scenes", lambda d: msr.is_one_film(d) and not msr.is_edit(d)),
          ("two_films", lambda d: d.clip.kind == mm.TWO_FILMS),
          ("outside_clips", lambda d: not d.clip.in_catalogue))


@dataclass(frozen=True)
class Verdict:
    """What one rule says about one clip."""

    film: str | None
    start_s: float | None   # as found, also when several is True
    several: bool

    def text(self) -> str:
        if self.film is None:
            return "no match"
        return f"{self.film}@" + ("several" if self.several else f"{self.start_s:.3f}")


def rule_verdict(d: mp.ClipData, limits: fusion.Thresholds) -> Verdict:
    """MS-1's proposed rule on MS-1's lines (multiscene_report.proposed_outcome)."""
    answer = mp.pooled_answer(d, limits, one_line_for=mp.portrait_only(d))
    strengths = (mp.flag_strength(answer, c, d.portrait, True) for c in mp.CHANNELS)
    several = (msr.raised(msr.Flagged(d, *strengths, True), MIN_SCENE_FRAMES, 1.0)
               or msr.second_film_share(d, limits) >= 1)
    fused = answer.fused
    return Verdict(fused.film, fused.start_s, several and fused.accepted)


def live_verdict(record: evaluate.QueryRecord, limits: fusion.Thresholds) -> Verdict:
    """The matcher's. The start is taken before the flag hides it, to compare it too."""
    portrait = bool(record.portrait)
    fused = query.fuse_results(record.audio, record.video, portrait, limits)[1]
    return Verdict(fused.film, fused.start_s, query.several_scenes(
        record.audio, record.video, fused.film, portrait, limits))


def same_start(a: Verdict, b: Verdict) -> bool:
    if a.start_s is None or b.start_s is None:
        return a.start_s is b.start_s
    return abs(a.start_s - b.start_s) <= SAME_START_S


def outcome(d: mp.ClipData, v: Verdict) -> str:
    branch = fusion.NO_MATCH if v.film is None else fusion.AGREE   # only "accepted" is read
    return mp.user_outcome(d.clip, fusion.Fused(v.film, v.start_s, branch), v.several)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def manifest_row(clip: mm.MultiClip) -> evaluate.ManifestRow:
    """A practice clip as evaluate counts it: its first scene's film and start."""
    return evaluate.ManifestRow(clip.path, clip.scenes[0].film_id, clip.scenes[0].film_start_s,
                                clip.path.stem, clip.in_catalogue, SPLIT)


_conns: tuple = ()


def _open_worker() -> None:
    global _conns
    _conns = (open_db(), open_video_db())


def _run(job: tuple[evaluate.ManifestRow, bool]) -> evaluate.QueryRecord:
    return evaluate.run_query(*_conns, *job)


def run_all(rows: list[evaluate.ManifestRow], workers: int) -> list[evaluate.QueryRecord]:
    has_audio = evaluate.source_has_audio(r.film_id for r in rows)
    records, started = [], time.perf_counter()
    with ProcessPoolExecutor(workers, initializer=_open_worker) as pool:
        for record in pool.map(_run, [(r, has_audio[r.film_id]) for r in rows]):
            records.append(record)
            if len(records) % PROGRESS_CLIPS == 0 or len(records) == len(rows):
                print(f"  [{len(records)}/{len(rows)}] {time.perf_counter() - started:.0f} s",
                      file=sys.stderr, flush=True)
    return records


def saved(csv_path: Path, rows: list[evaluate.ManifestRow]) -> list[evaluate.QueryRecord]:
    evaluate.csv_rule(csv_path, only=evaluate.ALL_LINES_RULE)
    return evaluate.read_queries_csv(csv_path, rows,
                                     evaluate.source_has_audio(r.film_id for r in rows))


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


Compared = list[tuple[mp.ClipData, Verdict, Verdict]]   # (clip, MS-1's rule, the matcher)


def compare(clips: list[mp.ClipData], records: list[evaluate.QueryRecord],
            limits: fusion.Thresholds) -> Compared:
    by_path = {r.row.path.as_posix(): r for r in records}
    assert len(by_path) == len(clips), f"{len(by_path)} records for {len(clips)} clips"
    return [(d, rule_verdict(d, limits), live_verdict(by_path[d.row.path], limits))
            for d in clips]


def outcome_table(compared: Compared) -> list[str]:
    """What a user sees, per group: the rule's counts, then the matcher's."""
    rows = []
    for name, keep in GROUPS:
        some = [c for c in compared if keep(c[0])]
        for label, which in (("ms1_rule", 1), ("matcher", 2)):
            found = [outcome(c[0], c[which]) for c in some]
            rows.append(f"{name},{label},{len(some)},{msr.outcome_cells(found)}")
    return table("outcomes", "clips,by,n," + ",".join(mp.OUTCOMES), rows)


def report(compared: Compared, limits: fusion.Thresholds) -> list[str]:
    different = [(d, rule, live) for d, rule, live in compared
                 if (rule.film, rule.several) != (live.film, live.several)
                 or outcome(d, rule) != outcome(d, live)]
    moved = [(d, rule, live) for d, rule, live in compared
             if rule.film == live.film and not same_start(rule, live)]
    lines = [f"thresholds: audio={limits.audio} landscape={limits.landscape} "
             f"portrait={limits.portrait} scene_frames={MIN_SCENE_FRAMES}",
             f"same_decision: {len(compared) - len(different)}/{len(compared)}"]
    lines += table("different_decisions", "clip,ms1_rule,matcher",
                   [f"{msr.name_of(d)},{a.text()},{b.text()}" for d, a, b in different])
    lines += table("same_film_other_start", "clip,ms1_rule_s,matcher_s,flagged",
                   [f"{msr.name_of(d)},{a.start_s:.3f},{b.start_s:.3f},{b.several}"
                    for d, a, b in moved])
    return lines + outcome_table(compared)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check the matcher against MS-1's rule.")
    parser.add_argument("--multiscene", nargs="+", required=True, metavar="STEM")
    parser.add_argument("--dev", nargs="+", required=True, metavar="STEM")
    parser.add_argument("--from-csv", nargs=2, type=Path, metavar=("DEV_CSV", "PRACTICE_CSV"))
    parser.add_argument("--workers", type=int, default=WORKERS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    limits = fusion.DEFAULT_THRESHOLDS
    dev_rows = evaluate.load_manifest(evaluate.MANIFEST_PATH, SPLIT)
    practice_clips = ms.load_clips(ms.MULTISCENE)
    practice_rows = [manifest_row(c) for c in practice_clips]
    try:
        clips = (msr.load(args.dev, ms.load_clips(ms.DEV), None)
                 + msr.load(args.multiscene, practice_clips, None))
        if args.from_csv:
            dev, practice = (saved(p, rows) for p, rows in zip(args.from_csv,
                                                               (dev_rows, practice_rows)))
        else:
            stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
            records = run_all(dev_rows + practice_rows, args.workers)
            dev, practice = records[:len(dev_rows)], records[len(dev_rows):]
            for split, some in ((SPLIT, dev), (PRACTICE, practice)):
                path = evaluate.queries_csv_path(split, stamp)
                evaluate.write_queries_csv(some, path, limits)
                print(f"queries_csv: {path.as_posix()}")
    except (OSError, KeyError, ValueError, AssertionError) as problem:
        print(f"error: {problem}\nhelp[1]:\n  Pass the stems measure_multiscene.py wrote")
        return 1
    print("\n".join(report(compare(clips, dev + practice, limits), limits)))
    print("help[1]:\n  Run `scripts/compare_decisions.py <before_csv> <dev_queries_csv>`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
