#!/usr/bin/env python3
"""Task 1b-measure: frame-level signals on every dev portrait answer (measure only).

Run from the project root (about 15-20 minutes: up to three video passes per
clip, then one sequential decode of each indexed film):

    caffeinate -i .venv/bin/python scripts/measure_portrait_signals.py \\
        --queries-csv reports/2026-11-29_2234_dev_queries.csv \\
        --f0c-csv reports/2026-11-29_1318_f0c_signals.csv

Every dev portrait clip (positives P0, P1, P2; negatives P0, P1), passes from
measure_fusion_signals.run_passes. Per pass, with Task 1a-frames' code
(measure_frame_confusion: best-match rule, contributions, landing, brightness):
- variety: film_frame_clusters (single-linkage clusters of the matched film
  frames' stored hashes), top_frame_share, beside voting_frames;
- closest vote: min and contribution-weighted mean best_hamming;
- brightness gap: contribution-weighted mean |query - film window| brightness.

Identity first: every live P0 against the dev queries CSV (film, confidence,
other_films, line validity) and every P1/P2 named in the F0c CSV.

Descriptive only: no value is chosen. Nothing in sceneit/ or the index is
changed. Inputs named *test* are refused.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_frame_confusion as fc  # noqa: E402  (sibling scripts)
import measure_frame_signals as fb  # noqa: E402
import measure_fusion_signals as f0  # noqa: E402
import measure_line_signals as f0c  # noqa: E402
import portrait_wrong_film_report as pw  # noqa: E402
from milestone_report import load  # noqa: E402

from sceneit import evaluate  # noqa: E402
from sceneit.video_index import VIDEO_DB_PATH, open_video_db  # noqa: E402

SPLIT = "dev"
SUFFIX = "_portrait_signals"

RIGHT_P0 = "right_p0"              # right film, start within tolerance
WRONG_PLACE_P0 = "wrong_place_p0"  # right film, start further off
WRONG_FILM_P0 = "wrong_film_p0"    # positive, P0 on another film
NO_FILM = "no_film"                # the pass named no film
RUNNER_P1 = "runner_p1"            # positive, true film removed
RUNNER_P2 = "runner_p2"            # positive, true film and P1's film removed
NEGATIVE_P0 = "negative_p0"
NEGATIVE_P1 = "negative_p1"
GROUPS = (RIGHT_P0, WRONG_PLACE_P0, WRONG_FILM_P0, RUNNER_P1, RUNNER_P2,
          NEGATIVE_P0, NEGATIVE_P1, NO_FILM)
WRONG_GROUPS = (WRONG_FILM_P0, RUNNER_P1, RUNNER_P2, NEGATIVE_P0, NEGATIVE_P1)
POOLED = "wrong_pooled"

# Signal name -> True when the wrong side is the high side. The directions are
# fixed before the run from Task 1a-frames' finding (wrong votes: one held-still
# image, at the edge of the radius, large brightness gap); they are not fitted.
SIGNALS = {
    "voting_frames": False,
    "film_frame_clusters": False,
    "top_frame_share": True,
    "min_hamming": True,
    "wmean_hamming": True,
    "wmean_brightness_gap": True,
}
# One signal per family for the 0-3 table (variety, closest vote, brightness).
PRIMARY = ("film_frame_clusters", "min_hamming", "wmean_brightness_gap")

# Split of the clusters overlap by voting frames (set by the task, 1b plan
# review), and the "few clusters" listing (Task 1a-frames' "2 or fewer").
# Descriptions of the data, not tuned values.
FEW_VOTES = 2
FEW_CLUSTERS = 2


# ---------------------------------------------------------------------------
# Samples (pure)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Sample:
    """One clip x pass."""

    clip: str
    distortion: str
    in_catalogue: bool
    segment: tuple[str, float]   # (film_id, true start): every version shares it
    pass_no: int
    group: str
    film: str | None
    confidence: float
    other_films: float | None
    line_valid: bool | None
    hashable: int
    clip_clusters: int           # clusters of the query clip's own hashable frames
    q3: bool                     # fused answer from portrait video alone (Task 1a Q3)
    signals: dict | None         # None when the pass named no film


def pass_group(in_catalogue: bool, pass_no: int, p0_outcome: str | None, film: str | None) -> str:
    """The outcome group of one pass. p0_outcome is f0.outcome for P0."""
    if film is None:
        return NO_FILM
    if not in_catalogue:
        return (NEGATIVE_P0, NEGATIVE_P1)[pass_no]
    if pass_no == 0:
        return {f0.OUTCOME_CORRECT: RIGHT_P0, f0.OUTCOME_WRONG_PLACE: WRONG_PLACE_P0,
                f0.OUTCOME_WRONG_FILM: WRONG_FILM_P0}[p0_outcome]
    return (None, RUNNER_P1, RUNNER_P2)[pass_no]


def pass_signals(pf: fc.PassFrames, summary: fc.PassSummary) -> dict:
    """The six signal values of one pass, from Task 1a-frames' per-frame data."""
    voting = sorted(pf.voting)
    assert voting, (pf.stem, pf.pass_no, "a pass with a film has voting frames")
    hammings = {q: pf.best[q].hamming for q in voting}
    return {
        "voting_frames": len(voting),
        "film_frame_clusters": summary.land.film_frame_clusters,
        "top_frame_share": summary.land.top_frame_share,
        "min_hamming": min(hammings.values()),
        "wmean_hamming": fc.weighted_mean(hammings, pf.contribution),
        "wmean_brightness_gap": summary.mean_brightness_gap,
    }


def judged(samples: list[Sample], group: str) -> list[Sample]:
    """The group's samples fusion could accept: a film and a valid line."""
    return [s for s in samples if s.group == group and s.signals and s.line_valid]


def wrong_samples(samples: list[Sample]) -> list[Sample]:
    return [s for g in WRONG_GROUPS for s in judged(samples, g)]


# ---------------------------------------------------------------------------
# Overlap (pure)
# ---------------------------------------------------------------------------


def right_extreme(values: list[float], wrong_high: bool) -> float | None:
    """The right-side value nearest the wrong side; None without values."""
    if not values:
        return None
    return max(values) if wrong_high else min(values)


def beyond(value: float, extreme: float, wrong_high: bool) -> bool:
    return value > extreme if wrong_high else value < extreme


@dataclass(frozen=True)
class Overlap:
    beyond: evaluate.Proportion
    at: evaluate.Proportion
    beyond_segments: int
    segments: int


def overlap(wrong: list[Sample], signal: str, extreme: float | None) -> Overlap:
    """Wrong samples strictly beyond the right extreme, and exactly at it."""
    n, segments = len(wrong), len({s.segment for s in wrong})
    if extreme is None:
        return Overlap(evaluate.Proportion(0, 0), evaluate.Proportion(0, 0), 0, segments)
    high = SIGNALS[signal]
    out = [s for s in wrong if beyond(s.signals[signal], extreme, high)]
    at = sum(1 for s in wrong if s.signals[signal] == extreme)
    return Overlap(evaluate.Proportion(len(out), n), evaluate.Proportion(at, n),
                   len({s.segment for s in out}), segments)


def hit_count(sample: Sample, extremes: dict[str, float | None]) -> int:
    """How many PRIMARY signals put the sample beyond the right extreme."""
    return sum(1 for name in PRIMARY if extremes[name] is not None
               and beyond(sample.signals[name], extremes[name], SIGNALS[name]))


def extremes_of(right: list[Sample]) -> dict[str, float | None]:
    return {name: right_extreme([s.signals[name] for s in right], high)
            for name, high in SIGNALS.items()}


# ---------------------------------------------------------------------------
# Identity (live passes against the CSVs)
# ---------------------------------------------------------------------------


def same_validity(live: bool | None, expected: bool | None) -> bool:
    return live == expected


def _csv_bool(text: str) -> bool | None:
    return None if text == "" else f0c._parse_bool(text)


def identity_checks(runs, queries_by_stem, f0c_by_stem) -> list[tuple]:
    """(clip, pass, ok): P0 of every clip against the queries CSV (line validity
    included); P1/P2 against the F0c CSV wherever it has the clip."""
    out = []
    for stem, run in sorted(runs.items()):
        q = queries_by_stem[stem]
        clip, number, ok = fc.queries_p0_check(stem, run, q)
        out.append((clip, number, ok and same_validity(run.passes[0].line_valid,
                                                       _csv_bool(q["video_line_valid"]))))
        if stem in f0c_by_stem:
            expected = f0c_by_stem[stem].passes
            for clip, number, ok in fc.f0c_pass_checks(stem, run, f0c_by_stem[stem], (1, 2)):
                out.append((clip, number, ok and same_validity(run.passes[number].line_valid,
                                                               expected[number].valid)))
    return out


# ---------------------------------------------------------------------------
# Live measurement
# ---------------------------------------------------------------------------


def all_stored_hashes(conn) -> dict[str, dict[tuple[int, int], int]]:
    """Every stored hash of every indexed film, one scan per film (fc.stored_hashes)."""
    last = dict(conn.execute("SELECT film_id, MAX(frame_no) FROM hashes GROUP BY film_id"))
    return {film: fc.stored_hashes(conn, film, set(range(top + 1)))
            for film, top in sorted(last.items())}


def slim(run: fc.ClipRun) -> fc.ClipRun:
    """The run without decoded pictures or lookups (what summarise still needs)."""
    frames = fb.ClipFrames([], run.frames.hash_of, run.frames.detail_of)
    passes = tuple(replace(p, lookup=None) if isinstance(p, fc.PassLook) else p
                   for p in run.passes)
    return fc.ClipRun(run.row, frames, run.looks, passes)


def clip_passes(conn, row, stored):
    """(slim run, {pass: PassFrames}) for one clip; lookups are dropped afterwards."""
    run = fc.run_clip(conn, row)
    assert run.frames.frames[0].shape[1] < run.frames.frames[0].shape[0], (row.path, "portrait")
    frames_of = {n: fc.pass_frames(run, n, stored) for n, p in enumerate(run.passes)
                 if isinstance(p, fc.PassLook) and p.film is not None}
    return slim(run), frames_of


def film_needs(frames_of) -> dict[str, dict[int, set[int]]]:
    """film -> frame -> windows, for every voting frame's best match."""
    needs: dict[str, dict[int, set[int]]] = {}
    for pf in frames_of.values():
        for q in pf.voting:
            b = pf.best[q]
            needs.setdefault(pf.film, {}).setdefault(b.film_frame, set()).add(b.window)
    return needs


def ran(p) -> bool:
    """run_passes returns F0's EMPTY_PASS for a pass it skipped."""
    return isinstance(p, fc.PassLook)


def to_sample(run: fc.ClipRun, pass_no: int, summary, q3: set[str]) -> Sample:
    row, p = run.row, run.passes[pass_no]
    p0_outcome = f0.outcome(row, run.passes[0]) if pass_no == 0 else None
    return Sample(
        row.path.stem, row.distortion_type, row.in_catalogue, (row.film_id, row.true_start_s),
        pass_no, pass_group(row.in_catalogue, pass_no, p0_outcome, p.film), p.film,
        p.confidence, p.other_films, p.line_valid, len(run.frames.hash_of),
        fb.cluster_count(list(run.frames.hash_of.values())), row.path.stem in q3,
        pass_signals(summary.pf, summary) if summary else None)


def measure(args):
    started = time.monotonic()
    with args.queries_csv.open(newline="") as fh:
        queries = {Path(r["path"]).stem: r for r in csv.DictReader(fh)}
    rows = [r for r in evaluate.load_manifest(args.manifest, SPLIT)
            if queries[r.path.stem]["portrait"] == "true"]
    q3 = {r.row.path.stem for r in pw.video_only_portrait(load(args.queries_csv, args.manifest,
                                                                SPLIT))}
    f0c_by_stem = {Path(r.path).stem: r for r in f0c.read_rows(args.f0c_csv)
                   if r.group == f0.PORTRAIT_GROUP}
    conn = open_video_db(VIDEO_DB_PATH)
    stored_by_film = all_stored_hashes(conn)

    def stored(film, frame, window):
        return stored_by_film[film][(frame, window)]

    runs, frames_of = {}, {}
    for number, row in enumerate(rows, start=1):
        print(f"[{number}/{len(rows)}] {row.path.stem}", file=sys.stderr)
        runs[row.path.stem], passes = clip_passes(conn, row, stored)
        frames_of.update({(row.path.stem, n): pf for n, pf in passes.items()})
    checks = identity_checks(runs, queries, f0c_by_stem)
    windows = {}
    for film, wanted in sorted(film_needs(frames_of).items()):
        print(f"decoding {film}", file=sys.stderr)
        windows[film], _ = fc.film_windows(film, wanted, stored_by_film[film], set())
    summaries = {key: fc.summarise(runs[key[0]], pf, windows, stored)
                 for key, pf in frames_of.items()}
    samples = [to_sample(run, n, summaries.get((stem, n)), q3)
               for stem, run in sorted(runs.items())
               for n, p in enumerate(run.passes) if ran(p)]
    return samples, checks, windows, len(q3), time.monotonic() - started


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


CSV_COLUMNS = (("clip", "distortion", "in_catalogue", "pass", "group", "film", "confidence",
                "other_films", "line_valid", "hashable", "clip_clusters", "q3")
               + tuple(SIGNALS))


def csv_row(s: Sample) -> list[str]:
    values = [s.clip, s.distortion, s.in_catalogue, f"P{s.pass_no}", s.group, s.film,
              s.confidence, s.other_films, s.line_valid, s.hashable, s.clip_clusters, s.q3]
    values += [s.signals[name] if s.signals else None for name in SIGNALS]
    return [fc._num(v) for v in values]


def write_csv(samples: list[Sample], path: Path) -> None:
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(csv_row(s) for s in samples)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def _p(proportion: evaluate.Proportion) -> str:
    return f"{proportion.k}/{proportion.n},{evaluate.format_proportion(proportion)}"


def head_lines(args, samples, checks, windows, q3_count, seconds) -> list[str]:
    ok = sum(1 for *_, good in checks if good)
    every = [w.extraction_hamming for film in windows for w in windows[film].values()]
    clips = len({s.clip for s in samples})
    lines = [f"portrait_signals: split={SPLIT} clips={clips} passes={len(samples)} "
             f"queries_csv={args.queries_csv.as_posix()} f0c_csv={args.f0c_csv.as_posix()}",
             f"identity_expected: {len(checks)} (P0 of every clip against the queries CSV, "
             "line validity included; P1/P2 named in the F0c CSV)",
             f"identity: {ok}/{len(checks)}"]
    lines += [f"identity_mismatch: {stem} P{n}" for stem, n, good in checks if not good]
    lines += [f"extraction_check: max_hamming={max(every)} n={len(every)} "
              f"nonzero={sum(1 for h in every if h)}",
              f"q3_clips: {q3_count} (dev portrait positives fused from video alone)",
              f"run_seconds: {seconds:.0f}",
              "judged: a pass with a film and a valid line (fusion rejects an invalid line); "
              "every section below uses judged passes only, the CSV keeps all"]
    rows = []
    for g in GROUPS:
        mine = [s for s in samples if s.group == g]
        rows.append(f"{g},{len(mine)},{len(judged(samples, g))},"
                    f"{sum(1 for s in mine if s.signals and not s.line_valid)},"
                    f"{len({s.segment for s in judged(samples, g)})}")
    return lines + pw.table("passes", "group,passes,judged,invalid_line,judged_segments", rows)


def distribution_lines(samples: list[Sample]) -> list[str]:
    rows = []
    for name in SIGNALS:
        for g in GROUPS[:-1]:
            values = [s.signals[name] for s in judged(samples, g)]
            rows.append(f"{name},{g},{pw.distribution(values).cells()}")
        values = [s.signals[name] for s in wrong_samples(samples)]
        rows.append(f"{name},{POOLED},{pw.distribution(values).cells()}")
    right = judged(samples, RIGHT_P0)
    by_distortion = []
    for name in SIGNALS:
        for d in evaluate.ordered_distortions(s.distortion for s in right):
            values = [s.signals[name] for s in right if s.distortion == d]
            by_distortion.append(f"{name},{d},{pw.distribution(values).cells()}")
    return (pw.table("distribution", "signal,group,n,min,median,max", rows)
            + pw.table("right_p0_by_distortion", "signal,distortion,n,min,median,max",
                       by_distortion))


def overlap_rows(right: list[Sample], samples: list[Sample]) -> list[str]:
    """Per signal: right extreme, then wrong beyond/at per wrong group and pooled."""
    rows = []
    for name, high in SIGNALS.items():
        extreme = right_extreme([s.signals[name] for s in right], high)
        for g in WRONG_GROUPS + (POOLED,):
            wrong = wrong_samples(samples) if g == POOLED else judged(samples, g)
            o = overlap(wrong, name, extreme)
            rows.append(f"{name},{'high' if high else 'low'},{len(right)},{fc._num(extreme)},"
                        f"{g},{_p(o.beyond)},{o.beyond_segments}/{o.segments},{_p(o.at)}")
    return rows


OVERLAP_HEAD = ("signal,wrong_side,right_n,right_extreme,wrong_group,beyond,beyond_ci,"
                "beyond_segments/segments,at,at_ci")


def cluster_split_lines(samples: list[Sample]) -> list[str]:
    """Clusters overlap with right and wrong both split by voting frames."""
    rows = []
    for label, keep in ((f"<={FEW_VOTES}", lambda s: s.signals["voting_frames"] <= FEW_VOTES),
                        (f">{FEW_VOTES}", lambda s: s.signals["voting_frames"] > FEW_VOTES)):
        right = [s for s in judged(samples, RIGHT_P0) if keep(s)]
        wrong = [s for s in wrong_samples(samples) if keep(s)]
        extreme = right_extreme([s.signals["film_frame_clusters"] for s in right], False)
        o = overlap(wrong, "film_frame_clusters", extreme)
        rows.append(f"{label},{len(right)},{fc._num(extreme)},{_p(o.beyond)},"
                    f"{o.beyond_segments}/{o.segments},{_p(o.at)}")
    return pw.table("clusters_by_voting_frames",
                    "voting_frames,right_n,right_min_clusters,wrong_beyond,beyond_ci,"
                    "beyond_segments/segments,wrong_at,at_ci", rows)


def hit_lines(right: list[Sample], samples: list[Sample], name: str) -> list[str]:
    extremes = extremes_of(right)
    wrong = wrong_samples(samples)
    rows = []
    for hits in range(len(PRIMARY) + 1):
        mine = [s for s in wrong if hit_count(s, extremes) == hits]
        rows.append(f"{hits},{_p(evaluate.Proportion(len(mine), len(wrong)))},"
                    f"{len({s.segment for s in mine})}/{len({s.segment for s in wrong})}")
    return pw.table(name, "primary_signals_beyond,wrong,ci,segments/segments", rows) + [
        f"{name}_primary: {', '.join(PRIMARY)}"]


def few_cluster_lines(samples: list[Sample]) -> list[str]:
    few = sorted((s for s in judged(samples, RIGHT_P0)
                  if s.signals["film_frame_clusters"] <= FEW_CLUSTERS),
                 key=lambda s: (s.signals["film_frame_clusters"], s.clip))
    rows = [f"{s.clip},{s.distortion},{s.signals['voting_frames']}/{s.hashable},"
            f"{s.signals['film_frame_clusters']},{s.clip_clusters},{s.signals['min_hamming']},"
            f"{fc._num(s.signals['wmean_brightness_gap'])},{fc._num(s.q3)}" for s in few]
    return pw.table("right_p0_few_clusters",
                    "clip,distortion,voting/hashable,film_frame_clusters,clip_clusters,"
                    "min_hamming,wmean_brightness_gap,q3", rows) + [
        f"few_clusters: film_frame_clusters <= {FEW_CLUSTERS}; clip_clusters = clusters of "
        "the query clip's own hashable frames (1-2 = a held-still shot)"]


def format_report(args, samples, checks, windows, q3_count, seconds, csv_path) -> str:
    right = judged(samples, RIGHT_P0)
    right_q3 = [s for s in right if s.q3]
    lines = head_lines(args, samples, checks, windows, q3_count, seconds)
    lines += distribution_lines(samples)
    lines += pw.table("overlap", OVERLAP_HEAD, overlap_rows(right, samples))
    lines += cluster_split_lines(samples)
    lines += pw.table("overlap_q3", OVERLAP_HEAD, overlap_rows(right_q3, samples))
    lines += hit_lines(right, samples, "hits")
    lines += hit_lines(right_q3, samples, "hits_q3")
    lines += few_cluster_lines(samples)
    lines += ["beyond: strictly past the right-side value nearest the wrong side; at: equal "
              "to it. A description of the overlap, not a threshold.",
              "segments: distinct source segments (film, start) behind the count; versions "
              "of one segment are not independent",
              f"csv: {csv_path.as_posix()}",
              "help[1]:",
              "  Run `scripts/measure_portrait_signals.py --queries-csv <dev_queries_csv> "
              "--f0c-csv <f0c_csv>`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queries-csv", type=Path, required=True)
    parser.add_argument("--f0c-csv", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    args = parser.parse_args(argv)
    fix = ("Run `scripts/measure_portrait_signals.py --queries-csv <dev_queries_csv> "
           "--f0c-csv <f0c_csv>`")
    for path in (args.queries_csv, args.f0c_csv):
        if pw.refused(path):
            return pw.error(f"{path} looks like a test-split file; the test split is spent", fix)
    try:
        samples, checks, windows, q3_count, seconds = measure(args)
    except (OSError, ValueError, KeyError) as problem:
        return pw.error(str(problem), fix)
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    csv_path = evaluate.REPORTS_DIR / f"{stamp}{SUFFIX}.csv"
    write_csv(samples, csv_path)
    text = format_report(args, samples, checks, windows, q3_count, seconds, csv_path)
    out = evaluate.REPORTS_DIR / f"{stamp}{SUFFIX}.txt"
    out.write_text(text)
    print(text, end="")
    print(f"report: {out.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
