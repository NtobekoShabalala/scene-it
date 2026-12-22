#!/usr/bin/env python3
"""Task 1a: portrait video wrong-film risk, diagnosis only, on dev.

Run from the project root:

    .venv/bin/python scripts/portrait_wrong_film_report.py \\
        --queries-csv reports/2026-11-29_2234_dev_queries.csv \\
        --f0c-csv reports/2026-11-29_1318_f0c_signals.csv

Reads two saved dev CSVs (and data/manifest.csv); queries nothing, changes
nothing. Refuses any input whose file name contains "test": the test split
is spent. Refuses a queries CSV from task MS-2 on: the F0c scores are of one
line, and those CSVs add lines up. Prints the report and writes it to
reports/<stamp>_portrait_diagnosis.txt.

- q1: is F0c still valid? Its P0 video answer against the evaluate CSV,
  clip by clip, and the dev clips F0c does not cover.
- q2: portrait other_films (as fusion judges it: 0 for an invalid line) for
  correct P0, wrong P0, P1/P2 runner-ups on positives and P0 on negatives.
- q3: dev positives whose fused answer comes from portrait video alone.
- q4: correct against wrong (wrong P0 plus runner-ups) for each saved
  signal and the margin, plus a near-miss table, P1 ÷ P0 on correct clips.
- q5: every dev case where felix_busts_a_bubble and cosmos_laundromat named
  each other, at any rank, on any path.
- candidate safeguards: proposals only, with the numbers behind them.
"""
from __future__ import annotations

import argparse
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_fusion_signals as f0  # noqa: E402  (sibling script)
import measure_line_signals as f0c  # noqa: E402
from milestone_report import load  # noqa: E402

from sceneit import evaluate, fusion  # noqa: E402

THRESHOLDS = evaluate.ONE_LINE_RULE.thresholds   # the only rule main accepts
SPLIT = "dev"
# Inputs whose file name contains this are refused: the test split is spent.
REFUSED_NAME_PART = "test"
# The same 1.5 margin the thresholds use (docs/notes.md, Fusion).
MARGIN = f0c.FALLBACK_MARGIN
# Top values listed per sample kind (Q2) and closest races listed (Q4). Set by the task.
TOP_K = 5
NEAR_MISS_K = 10
# The confusion seen on the test split, studied on dev (Q5).
PAIR = ("felix_busts_a_bubble", "cosmos_laundromat")
REPORT_SUFFIX = "_portrait_diagnosis.txt"
PASS_NAMES = ("P0", "P1", "P2")

CORRECT = "correct_p0"          # right film, valid line, start within tolerance
WRONG_FILM = "wrong_film_p0"    # positive, P0 on another film
WRONG_PLACE = "wrong_place_p0"  # right film, start further off than tolerance
OTHER_P0 = "other_p0"           # no film, or located on an invalid line
RUNNER_P1 = "runner_up_p1"      # best film once the true film is removed
RUNNER_P2 = "runner_up_p2"      # best film once the true film and P1's are removed
NEGATIVE = "negative_p0"        # F0c negatives (the 4 older negative films only)
NEGATIVE_ALL = "negative_p0_all_dev"  # every dev negative, from the evaluate CSV
KINDS = (CORRECT, WRONG_FILM, WRONG_PLACE, OTHER_P0, RUNNER_P1, RUNNER_P2, NEGATIVE)
WRONG_KINDS = (WRONG_FILM, RUNNER_P1, RUNNER_P2)

SIGNALS = ("conf", "other_films", "other_films_clustered", "distinct_frames", "hashable")
MARGIN_SIGNAL = "margin"
JUDGED = "other_films"
MODE = "valid"   # an invalid line scores 0, as fusion rejects it


@dataclass(frozen=True)
class Sample:
    """One portrait pass of one dev clip, labelled by what it stands for."""

    clip: str
    distortion: str
    true_film: str
    kind: str
    line: f0c.LinePass
    margin: float | None   # this pass's other_films ÷ the next pass's; None for P2


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def num(value: float | None) -> str:
    if value is None:
        return evaluate.NOT_AVAILABLE
    if value == float("inf"):
        return "inf"
    return f"{value:.4f}"


def proportion_text(p: evaluate.Proportion) -> str:
    return f"{p.k}/{p.n} {evaluate.format_proportion(p)}"


def bool_text(value: bool | None) -> str:
    return evaluate.NOT_AVAILABLE if value is None else str(value).lower()


def clip_name(path: str) -> str:
    return Path(path).stem


@dataclass(frozen=True)
class Distribution:
    n: int
    low: float | None
    median: float | None
    high: float | None

    def cells(self) -> str:
        return f"{self.n},{num(self.low)},{num(self.median)},{num(self.high)}"


def distribution(values: list[float]) -> Distribution:
    if not values:
        return Distribution(0, None, None, None)
    return Distribution(len(values), min(values), statistics.median(values), max(values))


def table(name: str, columns: str, rows: list[str]) -> list[str]:
    """A house-format table; an empty one says so."""
    head = f"{name}[{len(rows)}]{{{columns}}}:"
    return [head] + ([f"  {r}" for r in rows] if rows else ["  (none)"])


# ---------------------------------------------------------------------------
# Q1: F0c against the evaluate CSV
# ---------------------------------------------------------------------------


def _same_p0(line: f0c.LinePass, video: evaluate.PathResult) -> bool:
    if line.film is None or video.film is None:
        return line.film == video.film
    return (line.film == video.film and line.confidence == video.confidence
            and line.other_films == video.other_films and line.valid == video.line_valid)


def video_rows(f0c_rows) -> list[f0c.LineRow]:
    return [r for r in f0c_rows if r.group in f0c.VIDEO_GROUPS]


def p0_identity(f0c_rows, records) -> tuple[dict[str, evaluate.Proportion], list[str]]:
    """Per video group: identical P0 (film, confidence, other_films, line) / compared."""
    by_path = {r.row.path.as_posix(): r for r in records}
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    differences = []
    for r in video_rows(f0c_rows):
        record = by_path.get(r.path)
        assert record is not None, f"{r.path} is not a dev clip of the queries CSV"
        same = _same_p0(r.passes[0], record.video)
        counts[r.group][0] += same
        counts[r.group][1] += 1
        if not same:
            differences.append(clip_name(r.path))
    return {g: evaluate.Proportion(k, n) for g, (k, n) in sorted(counts.items())}, differences


def uncovered_clips(f0c_rows, records) -> dict[tuple[str, str], list[str]]:
    """(film, orientation) → dev video clips that F0c has no row for."""
    covered = {r.path for r in video_rows(f0c_rows)}
    out: dict[tuple[str, str], list[str]] = defaultdict(list)
    for record in records:
        if record.portrait is None or record.row.path.as_posix() in covered:
            continue
        orientation = evaluate.PORTRAIT if record.portrait else evaluate.LANDSCAPE
        out[(record.row.film_id, orientation)].append(record.row.path.stem)
    return dict(sorted(out.items()))


# ---------------------------------------------------------------------------
# Samples
# ---------------------------------------------------------------------------


def judged(line: f0c.LinePass) -> float:
    return f0c.signal_value(JUDGED, line, MODE)


def p0_kind(r: f0c.LineRow) -> str:
    if not r.in_catalogue:
        return NEGATIVE
    p0 = r.passes[0]
    if r.outcome == f0.OUTCOME_CORRECT and p0.valid is True:
        return CORRECT
    return {f0.OUTCOME_WRONG_FILM: WRONG_FILM,
            f0.OUTCOME_WRONG_PLACE: WRONG_PLACE}.get(r.outcome, OTHER_P0)


def portrait_samples(f0c_rows) -> list[Sample]:
    """One sample per portrait pass that named a film (P2 exists on positives only)."""
    out = []
    for r in f0c_rows:
        if r.group != f0.PORTRAIT_GROUP:
            continue
        p0, p1, p2 = r.passes
        name = clip_name(r.path)
        out.append(Sample(name, r.distortion, r.film_id, p0_kind(r), p0,
                          f0.ratio(judged(p0), judged(p1))))
        if r.in_catalogue and p1.film is not None:
            out.append(Sample(name, r.distortion, r.film_id, RUNNER_P1, p1,
                              f0.ratio(judged(p1), judged(p2))))
        if r.in_catalogue and p2.film is not None:
            out.append(Sample(name, r.distortion, r.film_id, RUNNER_P2, p2, None))
    return out


def value(sample: Sample, signal: str) -> float | None:
    if signal == MARGIN_SIGNAL:
        return sample.margin
    return f0c.signal_value(signal, sample.line, MODE)


def of_kind(samples: list[Sample], *kinds: str) -> list[Sample]:
    return [s for s in samples if s.kind in kinds]


def portrait_negatives(records) -> list[tuple[str, str, str | None, float]]:
    """(clip, distortion, named film, judged other_films) for every dev portrait negative."""
    return [(r.row.path.stem, r.row.distortion_type, r.video.film,
             evaluate.judged_score(r, evaluate.VIDEO))
            for r in records
            if r.portrait and not r.row.in_catalogue and r.video.eligible]


def at_or_above(values: list[float], threshold: float) -> evaluate.Proportion:
    return evaluate.Proportion(sum(v >= threshold for v in values), len(values))


# ---------------------------------------------------------------------------
# Q2
# ---------------------------------------------------------------------------


def _kind_row(kind: str, samples: list[Sample]) -> str:
    values = [judged(s.line) for s in samples]
    invalid = sum(s.line.valid is False for s in samples)
    over = at_or_above(values, THRESHOLDS.portrait)
    return f"{kind},{distribution(values).cells()},{invalid},{over.k}"


def top_by_value(samples: list[Sample], k: int = TOP_K) -> list[Sample]:
    """Highest judged other_films first; ties by clip name."""
    return sorted(samples, key=lambda s: (-judged(s.line), s.clip, s.kind))[:k]


def grouped(samples: list[Sample], key) -> dict[str, list[Sample]]:
    out: dict[str, list[Sample]] = defaultdict(list)
    for s in samples:
        out[key(s)].append(s)
    return dict(sorted(out.items()))


def pair_key(s: Sample) -> str:
    return f"{s.true_film}->{s.line.film}"


def q2_lines(samples: list[Sample], negatives) -> list[str]:
    t = THRESHOLDS.portrait
    rows = [_kind_row(kind, of_kind(samples, kind)) for kind in KINDS]
    neg_values = [v for _, _, _, v in negatives]
    rows.append(f"{NEGATIVE_ALL},{distribution(neg_values).cells()},n/a,"
                f"{at_or_above(neg_values, t).k}")
    lines = [f"q2_threshold: other_films {t} (judged: an invalid line counts 0)"]
    lines += table("q2_other_films", f"kind,n,min,median,max,invalid_lines,at_or_above_{t}", rows)
    top = [f"{s.kind},{s.clip},{s.line.film},{num(judged(s.line))}"
           for kind in KINDS for s in top_by_value(of_kind(samples, kind))]
    neg_top = sorted(negatives, key=lambda n: (-n[3], n[0]))[:TOP_K]
    top += [f"{NEGATIVE_ALL},{c},{film},{num(v)}" for c, _, film, v in neg_top]
    lines += table(f"q2_top{TOP_K}", "kind,clip,named,other_films", top)
    by_distortion = [f"{kind},{d},{distribution([judged(s.line) for s in group]).cells()}"
                     for kind in KINDS
                     for d, group in grouped(of_kind(samples, kind), lambda s: s.distortion).items()]
    lines += table("q2_by_distortion", "kind,distortion,n,min,median,max", by_distortion)
    by_pair = [f"{kind},{pair},{distribution([judged(s.line) for s in group]).cells()},"
               f"{at_or_above([judged(s.line) for s in group], t).k}"
               for kind in WRONG_KINDS
               for pair, group in grouped(of_kind(samples, kind), pair_key).items()]
    lines += table("q2_by_pair", f"kind,true->named,n,min,median,max,at_or_above_{t}", by_pair)
    wrong = [judged(s.line) for s in of_kind(samples, *WRONG_KINDS)]
    lines.append(f"q2_wrong_at_or_above_threshold: {proportion_text(at_or_above(wrong, t))}")
    return lines


# ---------------------------------------------------------------------------
# Q3
# ---------------------------------------------------------------------------


def video_only_portrait(records) -> list[evaluate.QueryRecord]:
    """Dev positives, portrait, whose fused answer comes from video alone."""
    return [r for r in records
            if r.row.in_catalogue and r.portrait
            and evaluate.fused_answer(r, THRESHOLDS).branch == fusion.VIDEO_ONLY]


def _outcome(record: evaluate.QueryRecord) -> str:
    return evaluate.classify(record.row, evaluate.decide(record, evaluate.FUSED, THRESHOLDS))


def q3_lines(records) -> list[str]:
    at_stake = video_only_portrait(records)
    by_distortion: dict[str, list[evaluate.QueryRecord]] = defaultdict(list)
    for r in at_stake:
        by_distortion[r.row.distortion_type].append(r)
    rows = []
    for d in evaluate.ordered_distortions(by_distortion):
        group = by_distortion[d]
        located = sum(_outcome(r) == evaluate.LOCATED for r in group)
        rows.append(f"{d},{distribution([r.video.other_films for r in group]).cells()},{located}")
    clips = [f"{r.row.path.stem},{r.row.distortion_type},{num(r.video.other_films)},{_outcome(r)}"
             for r in sorted(at_stake, key=lambda r: (r.video.other_films, r.row.path.stem))]
    portrait_positives = sum(bool(r.portrait) and r.row.in_catalogue for r in records)
    return ([f"q3_video_only_portrait_positives: {len(at_stake)} of {portrait_positives}"]
            + table("q3_by_distortion", "distortion,n,min,median,max,fused_located", rows)
            + table("q3_clips", "clip,distortion,other_films,fused_outcome", clips))


# ---------------------------------------------------------------------------
# Q4
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Separation:
    signal: str
    lowest_correct: float | None
    highest_wrong: float | None
    threshold: float | None   # MARGIN × highest wrong
    kept: evaluate.Proportion  # correct at or above threshold / portrait positives

    @property
    def gap(self) -> float | None:
        if self.lowest_correct is None or self.highest_wrong is None:
            return None
        return self.lowest_correct - self.highest_wrong


def separability(samples: list[Sample], signal: str, positives: int) -> Separation:
    correct = [value(s, signal) for s in of_kind(samples, CORRECT)]
    wrong = [v for s in of_kind(samples, *WRONG_KINDS) if (v := value(s, signal)) is not None]
    highest = max(wrong) if wrong else None
    threshold = None if highest is None else f0c.margin_threshold(highest, MARGIN)
    kept = sum(threshold is None or v >= threshold for v in correct)
    return Separation(signal, min(correct) if correct else None, highest, threshold,
                      evaluate.Proportion(kept, positives))


def near_miss(samples: list[Sample]) -> list[tuple[Sample, float]]:
    """(correct P0 sample, its P1 other_films ÷ P0 other_films), closest race first."""
    p1_by_clip = {s.clip: s for s in of_kind(samples, RUNNER_P1)}
    out = []
    for s in of_kind(samples, CORRECT):
        p1 = p1_by_clip.get(s.clip)
        p1_value = judged(p1.line) if p1 else 0.0
        out.append((s, f0.ratio(p1_value, judged(s.line))))
    return sorted(out, key=lambda pair: (-pair[1], pair[0].clip))


def _near_miss_lines(samples: list[Sample]) -> list[str]:
    races = near_miss(samples)
    p1_by_clip = {s.clip: s for s in of_kind(samples, RUNNER_P1)}
    lines = [f"q4_near_miss_p1_over_p0: {distribution([r for _, r in races]).cells()} "
             "(n,min,median,max; 1.0 = the best wrong film tied the right one)"]
    rows = []
    for s, r in races[:NEAR_MISS_K]:
        p1 = p1_by_clip.get(s.clip)
        rows.append(f"{s.clip},{s.distortion},{s.true_film}->{p1.line.film if p1 else '-'},"
                    f"{num(judged(s.line))},{num(judged(p1.line) if p1 else 0.0)},{num(r)}")
    return lines + table(f"q4_near_miss_top{NEAR_MISS_K}",
                         "clip,distortion,true->p1,p0_other_films,p1_other_films,p1_over_p0", rows)


Q4_NOTES = (
    "note: wrong = wrong P0 plus P1/P2 runner-ups. Dev has no portrait P0 on a wrong film, so",
    "  the runner-ups stand in for 'a wrong film that won'. A runner-up is the best wrong film",
    "  with the true film removed. A real wrong winner beats a present true film, usually",
    "  because the true match is weak, so it may score higher, and its correct rival lower,",
    "  than these runner-ups suggest.",
    "note: the margin's wrong side is P1 ÷ P2, the true film absent, not the true film",
    "  present and beaten. P2 samples have no margin.",
    "note: hashable is a property of the clip, not of the answer; its line is descriptive.",
)


def _caution_lines(samples: list[Sample]) -> list[str]:
    wrong = [judged(s.line) for s in of_kind(samples, *WRONG_KINDS)]
    highest = max(wrong) if wrong else None
    return [f"caution: dev's highest wrong other_films is {num(highest)}, below the current "
            f"threshold {THRESHOLDS.portrait}.",
            "caution: Milestone 1 already showed a real wrong winner can score above every dev",
            "  runner-up. A gap on dev is not evidence of safety, and no value is chosen here."]


def q4_lines(samples: list[Sample], positives: int) -> list[str]:
    rows = []
    for signal in SIGNALS + (MARGIN_SIGNAL,):
        s = separability(samples, signal, positives)
        rows.append(f"{signal},{num(s.lowest_correct)},{num(s.highest_wrong)},{num(s.gap)},"
                    f"{num(s.threshold)},{proportion_text(s.kept)}")
    n_correct, n_wrong = len(of_kind(samples, CORRECT)), len(of_kind(samples, *WRONG_KINDS))
    current = evaluate.Proportion(
        sum(judged(s.line) >= THRESHOLDS.portrait for s in of_kind(samples, CORRECT)), positives)
    return ([f"q4_samples: correct={n_correct} wrong={n_wrong} portrait_positives={positives}",
             f"q4_other_films_kept_at_current_threshold_{THRESHOLDS.portrait}: "
             f"{proportion_text(current)}"]
            + table("q4_separability",
                    f"signal,lowest_correct,highest_wrong,gap,{MARGIN}x_highest_wrong,kept", rows)
            + _near_miss_lines(samples) + list(Q4_NOTES) + _caution_lines(samples))


# ---------------------------------------------------------------------------
# Q5
# ---------------------------------------------------------------------------


def _other_of_pair(film: str) -> str | None:
    if film not in PAIR:
        return None
    return PAIR[1] if film == PAIR[0] else PAIR[0]


def f0c_pair_cases(f0c_rows) -> list[tuple[f0c.LineRow, str, f0c.LinePass]]:
    """(row, pass name, pass) where one film of PAIR named the other, any group and rank."""
    out = []
    for r in f0c_rows:
        other = _other_of_pair(r.film_id)
        if other is None:
            continue
        out += [(r, name, p) for name, p in zip(PASS_NAMES, r.passes) if p.film == other]
    return out


def query_pair_cases(records) -> list[tuple[evaluate.QueryRecord, str]]:
    """(record, path) where the evaluate CSV's answer on that path names the other film."""
    out = []
    for r in records:
        other = _other_of_pair(r.row.film_id)
        if other is not None:
            out += [(r, path) for path in evaluate.PATHS if r.path(path).film == other]
    return out


def frame_script_clips(f0c_cases, dev_paths: set[str]) -> list[str]:
    """Dev video clips the proposed frame-level script would run on."""
    paths = sorted({r.path for r, _, _ in f0c_cases if r.group in f0c.VIDEO_GROUPS})
    assert all(p in dev_paths for p in paths), "frame-level proposal must use dev clips only"
    return [clip_name(p) for p in paths]


def q5_lines(f0c_rows, records) -> list[str]:
    cases = f0c_pair_cases(f0c_rows)
    rows = [f"{clip_name(r.path)},{r.group},{name},{p.film},{num(p.start_s)},"
            f"{num(p.confidence)},{num(p.other_films)},{bool_text(p.valid)}"
            for r, name, p in cases]
    lines = table("q5_f0c_cases", "clip,group,pass,named,start_s,confidence,other_films,valid",
                  rows)
    answers = [f"{r.row.path.stem},{path},{r.path(path).film},{num(r.path(path).start_s)},"
               f"{num(evaluate.judged_score(r, path))},"
               f"{bool_text(evaluate.path_answer(r, path, THRESHOLDS).clears())}"
               for r, path in query_pair_cases(records)]
    lines += table("q5_evaluate_answers", "clip,path,named,start_s,judged_score,cleared", answers)
    dev_paths = {r.row.path.as_posix() for r in records}
    clips = frame_script_clips(cases, dev_paths)
    lines += table("q5_frame_script_clips", "clip", clips)
    lines += [
        "q5_frame_script_proposal: not built. For each clip above (dev only), run P0 and the",
        "  pass that named the other film, and write per query frame: the matched index frame(s)",
        "  in each named film, Hamming distance, other-film match count, whether the frame voted",
        "  (near the line), plus a montage of query frame against matched film frame. Cost is",
        "  about 3 s per clip (F0b: 3 video passes per clip), well under a minute in all."]
    return lines


# ---------------------------------------------------------------------------
# Candidate safeguards (proposals only)
# ---------------------------------------------------------------------------


def candidate_lines(samples: list[Sample], positives: int) -> list[str]:
    rows = []
    for signal in SIGNALS + (MARGIN_SIGNAL,):
        s = separability(samples, signal, positives)
        rows.append(f"{signal},{'yes' if s.gap is not None and s.gap > 0 else 'no'},"
                    f"{proportion_text(s.kept)}")
    races = [r for _, r in near_miss(samples)]
    return (table("candidate_safeguards", f"signal,dev_gap,kept_at_{MARGIN}x_highest_wrong", rows)
            + [f"candidate_near_miss: highest P1 ÷ P0 on a correct clip {num(max(races, default=None))}"
               " (a margin rule must sit above the closest dev race to cost no recall)",
               "candidate_note: proposals only, with no value chosen; dev's runner-ups are the",
               "  true film absent, and a dev gap is not evidence of safety (see q4 caution)."])


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def q1_lines(f0c_rows, records) -> tuple[list[str], bool]:
    identity, differences = p0_identity(f0c_rows, records)
    total = evaluate.Proportion(sum(p.k for p in identity.values()),
                                sum(p.n for p in identity.values()))
    uncovered = uncovered_clips(f0c_rows, records)
    valid = total.k == total.n
    lines = [f"q1_identical: {total.k}/{total.n} (P0 video film, confidence, other_films, line)"]
    lines += table("q1_by_group", "group,identical,compared",
                   [f"{g},{p.k},{p.n}" for g, p in identity.items()])
    lines += table("q1_differences", "clip", differences)
    lines += table("q1_uncovered", "film,orientation,clips",
                   [f"{film},{o},{len(c)}" for (film, o), c in uncovered.items()])
    lines += [f"q1_uncovered_total: {sum(len(c) for c in uncovered.values())}",
              f"f0c_valid: {str(valid).lower()}"]
    if not valid:
        lines += ["warning: F0c differs from the current matcher; q2-q5 rest on stale data.",
                  "  Re-run: caffeinate -i .venv/bin/python scripts/measure_line_signals.py "
                  "--split dev --f0-csv reports/2026-11-29_1113_fusion_signals.csv"]
    return lines, valid


def format_report(queries_csv: Path, f0c_csv: Path, f0c_rows, records) -> str:
    samples = portrait_samples(f0c_rows)
    positives = sum(bool(r.portrait) and r.row.in_catalogue for r in records)
    lines = [f"portrait_diagnosis: split={SPLIT} queries={len(records)} f0c_rows={len(f0c_rows)}",
             f"queries_csv: {queries_csv.as_posix()}",
             f"f0c_csv: {f0c_csv.as_posix()}",
             f"thresholds: portrait other_films={THRESHOLDS.portrait} margin={MARGIN}",
             evaluate.ONE_LINE_RULE.text()]
    lines += q1_lines(f0c_rows, records)[0]
    lines += q2_lines(samples, portrait_negatives(records))
    lines += q3_lines(records)
    lines += q4_lines(samples, positives)
    lines += q5_lines(f0c_rows, records)
    lines += candidate_lines(samples, positives)
    lines += ["help[1]:",
              "  Run `scripts/portrait_wrong_film_report.py --queries-csv <dev_queries_csv> "
              "--f0c-csv <f0c_signals_csv>`"]
    return "\n".join(lines) + "\n"


def refused(path: Path) -> bool:
    return REFUSED_NAME_PART in path.name


def error(text: str, fix: str) -> int:
    print(f"error: {text}")
    print(f"help[1]:\n  {fix}")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queries-csv", type=Path, required=True)
    parser.add_argument("--f0c-csv", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    parser.add_argument("--reports-dir", type=Path, default=evaluate.REPORTS_DIR)
    args = parser.parse_args(argv)
    for path in (args.queries_csv, args.f0c_csv):
        if refused(path):
            return error(f"{path} looks like a test-split file; the test split is spent",
                         "Pass the dev CSVs only")
    try:
        evaluate.csv_rule(args.queries_csv, only=evaluate.ONE_LINE_RULE)
        records = load(args.queries_csv, args.manifest, SPLIT)
        f0c_rows = f0c.read_rows(args.f0c_csv)
        report = format_report(args.queries_csv, args.f0c_csv, f0c_rows, records)
    except (OSError, AssertionError, KeyError, ValueError) as problem:
        return error(str(problem), "Pass a dev queries CSV from `sceneit evaluate` and an F0c CSV")
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    out = args.reports_dir / f"{stamp}{REPORT_SUFFIX}"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report)
    print(report, end="")
    print(f"written: {out.as_posix()}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
