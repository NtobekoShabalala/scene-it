#!/usr/bin/env python3
"""Step F0: which signals separate correct matches from noise, per path.

Run from the project root (long: three audio and three video passes per clip):

    caffeinate -i .venv/bin/python scripts/measure_fusion_signals.py --split dev

    .venv/bin/python scripts/measure_fusion_signals.py --from-csv reports/<stamp>_fusion_signals.csv

The second form rebuilds the summary from a saved signals CSV, with no queries.
--full adds every per-distortion row; --disagreements <queries_csv> picks the
evaluate CSV the audio/video disagreement table is read from (default: the
newest `reports/*_<split>_queries.csv`).

Passes per clip (the script knows the true film; the matcher does not):
- in-catalogue clip: P0 normal query; P1 with the true film excluded (the
  best wrong-film candidate: the runner-up when P0 is right, P0's own wrong
  film when it is not); P2 with the true film and P1's film excluded.
- negative clip: P0 normal; P1 with P0's film excluded.

Signals, per group (audio; video landscape; video portrait):
- conf: the pass's confidence.
- ratio: best ÷ runner-up. Correct: P0/P1. Noise: negatives P0/P1, in-catalogue
  P1/P2. A runner-up of 0 gives infinity.
- portrait only, wc<W>: window-consistent voting frames ÷ hashable frames, and
  wcratio<W>: that measure's best ÷ runner-up. A voting frame is a query frame
  with a match of the winning film within voting.REFIT_RESIDUAL_S of the line;
  it is consistent when one of its matched windows lies within ±W windows of
  the most common window (the mode over distinct (frame, window) pairs; a tie
  goes to the lower window number). Window n starts at
  x0 = (n − 1) × WINDOW_STRIDE_PX on the VIDEO_HEIGHT-px index frame (except a
  last window flush right when the width is not a whole number of steps).

Correct = located (right film, start within evaluate.START_TOLERANCE_S).
For each signal: lowest correct value, highest noise (negatives and
runner-ups apart), and recall at the highest threshold that lets no noise
through (value strictly above every noise value), with n and a Wilson 95%
interval. Eligibility follows `sceneit evaluate` (audio: source has audio and
the clip gives hashes; video: the clip has a video stream).
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sceneit import evaluate, media, voting
from sceneit.audio_query import query_decoded_with_speed
from sceneit.config import DEFAULT_SEED
from sceneit.fingerprint import clip_hashes, decode_clip_audio
from sceneit.index import CONFIDENCE_THRESHOLD, DB_PATH, NO_EXCLUSION, open_db
from sceneit.video_index import (VIDEO_CONFIDENCE_THRESHOLD, VIDEO_DB_PATH, open_video_db,
                                 result_from_lookup, video_lookup)

AUDIO_GROUP = "audio"
LANDSCAPE_GROUP = "video_landscape"
PORTRAIT_GROUP = "video_portrait"
GROUPS = (AUDIO_GROUP, LANDSCAPE_GROUP, PORTRAIT_GROUP)

# Window tolerances in window steps (WINDOW_STRIDE_PX each). Set by the task.
WINDOW_TOLERANCES = (0, 1, 2, 4)

PASSES = ("p0", "p1", "p2")
OUTCOME_CORRECT = "correct"           # located
OUTCOME_WRONG_PLACE = "wrong_place"   # right film, start too far off
OUTCOME_WRONG_FILM = "wrong_film"
OUTCOME_NONE = "no_film"
OUTCOME_NEGATIVE = "negative"

NOISE_NEGATIVE = "negatives"
NOISE_RUNNER_UP = "runner_ups"

INFINITY = math.inf
SIGNALS_SUFFIX = "_fusion_signals.csv"
DISAGREE_SUFFIX = "_fusion_disagreements.csv"


# ---------------------------------------------------------------------------
# One pass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PassResult:
    """One query pass: the film named, its start and confidence.

    consistent[W] (portrait video only) counts window-consistent voting
    frames; voting is the voting frame count; mode the mode window.
    """

    film: str | None
    start_s: float | None
    confidence: float
    hashable: int | None = None
    voting: int | None = None
    mode: int | None = None
    consistent: tuple[int, ...] | None = None   # one per WINDOW_TOLERANCES
    speed: float | None = None                  # fitted speed (audio_pass; not in the CSV)


EMPTY_PASS = PassResult(film=None, start_s=None, confidence=0.0)


def window_consistency(frame_windows: list[tuple[int, tuple[int, ...]]],
                       tolerances=WINDOW_TOLERANCES) -> tuple[int | None, int, tuple[int, ...]]:
    """(mode window, voting frames, consistent frames per tolerance).

    frame_windows: (query frame, windows of one match) for every near-line
    match of the winning film. The mode is taken over distinct (frame,
    window) pairs, a tie going to the lower window; a frame is consistent
    at W when any of its windows is within W of the mode.
    """
    per_frame: dict[int, set[int]] = {}
    for frame, windows in frame_windows:
        per_frame.setdefault(frame, set()).update(windows)
    if not per_frame:
        return None, 0, tuple(0 for _ in tolerances)
    counts = Counter(w for windows in per_frame.values() for w in windows)
    mode = min(counts, key=lambda w: (-counts[w], w))
    consistent = tuple(
        sum(any(abs(w - mode) <= tol for w in windows) for windows in per_frame.values())
        for tol in tolerances
    )
    return mode, len(per_frame), consistent


def audio_pass(conn, audio, exclude: frozenset[str]) -> PassResult:
    # No cascade: F0's signals are measured on the full query (experiment 6b's).
    result = query_decoded_with_speed(conn, audio, exclude_films=exclude, accept_threshold=None)
    if result is None or result.film_id is None:
        return EMPTY_PASS
    return PassResult(result.film_id, result.start_s, result.confidence, speed=result.speed)


def voting_matches(lookup) -> list[int]:
    """Indexes of the lookup's matches that vote for the winning line: the
    winning film's matches within voting.REFIT_RESIDUAL_S of it. [] without a line."""
    line = voting.best_line(lookup.matches)
    if line is None:
        return []
    near = voting.near_line_mask(lookup.matches, line, voting.REFIT_RESIDUAL_S)
    return [int(i) for i in near.nonzero()[0]]


def video_pass(conn, clip: Path, exclude: frozenset[str], portrait: bool) -> PassResult:
    lookup = video_lookup(conn, clip, exclude)
    result = result_from_lookup(conn, lookup)
    if result is None or result.film_id is None:
        return replace_hashable(EMPTY_PASS, lookup.hashable)
    found = PassResult(result.film_id, result.start_s, result.confidence, lookup.hashable)
    if not portrait:
        return found
    frame_windows = [(int(lookup.matches.voter_id[i]), lookup.windows[i])
                     for i in voting_matches(lookup)]
    mode, voting_frames, consistent = window_consistency(frame_windows)
    return PassResult(found.film, found.start_s, found.confidence, lookup.hashable,
                      voting_frames, mode, consistent)


def replace_hashable(result: PassResult, hashable: int) -> PassResult:
    return PassResult(result.film, result.start_s, result.confidence, hashable,
                      result.voting, result.mode, result.consistent)


def run_passes(query, true_film: str, in_catalogue: bool) -> tuple[PassResult, ...]:
    """(P0, P1, P2); query(exclude_films) runs one pass. P2 only in catalogue."""
    p0 = query(NO_EXCLUSION)
    if not in_catalogue:
        p1 = query(frozenset({p0.film})) if p0.film else EMPTY_PASS
        return p0, p1, EMPTY_PASS
    p1 = query(frozenset({true_film}))
    p2 = query(frozenset({true_film, p1.film})) if p1.film else EMPTY_PASS
    return p0, p1, p2


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GroupRow:
    """One clip on one group, as stored in the signals CSV."""

    path: str
    film_id: str
    distortion: str
    in_catalogue: bool
    group: str
    outcome: str
    passes: tuple[PassResult, ...]


def outcome(row: evaluate.ManifestRow, p0: PassResult) -> str:
    if not row.in_catalogue:
        return OUTCOME_NEGATIVE
    if p0.film is None:
        return OUTCOME_NONE
    if p0.film != row.film_id:
        return OUTCOME_WRONG_FILM
    located = abs(p0.start_s - row.true_start_s) <= evaluate.START_TOLERANCE_S
    return OUTCOME_CORRECT if located else OUTCOME_WRONG_PLACE


def ratio(best: float, runner_up: float) -> float:
    """best ÷ runner-up; infinity when the runner-up is 0 and best is not."""
    if runner_up == 0:
        return INFINITY if best > 0 else 0.0
    return best / runner_up


def window_score(p: PassResult, index: int) -> float:
    """Consistent voting frames at WINDOW_TOLERANCES[index] ÷ hashable frames."""
    if p.consistent is None or not p.hashable:
        return 0.0
    return p.consistent[index] / p.hashable


def signal_names(group: str) -> list[str]:
    names = ["conf", "ratio"]
    if group == PORTRAIT_GROUP:
        names += [f"wc{w}" for w in WINDOW_TOLERANCES]
        names += [f"wcratio{w}" for w in WINDOW_TOLERANCES]
    return names


def _measure(name: str):
    """The per-pass score a signal is built from."""
    if name in ("conf", "ratio"):
        return lambda p: p.confidence
    w = int(name.removeprefix("wcratio").removeprefix("wc"))
    index = WINDOW_TOLERANCES.index(w)
    return lambda p: window_score(p, index)


def signal_value(name: str, best: PassResult, runner_up: PassResult) -> float:
    score = _measure(name)
    if name.startswith("ratio") or name.startswith("wcratio"):
        return ratio(score(best), score(runner_up))
    return score(best)


def correct_value(name: str, r: GroupRow) -> float:
    p0, p1, _ = r.passes
    return signal_value(name, p0, p1)


def noise_value(name: str, r: GroupRow) -> tuple[str, float]:
    """(noise kind, value): a negative's P0, or an in-catalogue P1 (with P2)."""
    p0, p1, p2 = r.passes
    if not r.in_catalogue:
        return NOISE_NEGATIVE, signal_value(name, p0, p1)
    return NOISE_RUNNER_UP, signal_value(name, p1, p2)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SignalSummary:
    group: str
    signal: str
    lowest_correct: float | None
    noise_max: dict[str, float | None]
    noise_n: dict[str, int]
    threshold: float | None          # highest noise value; None without noise
    recall: evaluate.Proportion      # correct values above threshold / positives


def summarise_signal(rows: list[GroupRow], group: str, name: str,
                     correct_fn=None, noise_fn=None) -> SignalSummary:
    """Lowest correct, highest noise per kind, and recall with no noise through.

    correct_fn(row) -> value and noise_fn(row) -> (kind, value) default to
    F0's signal `name` (correct_value, noise_value); F0b passes its own.
    rows only need .group, .outcome and .in_catalogue.
    """
    correct_fn = correct_fn or (lambda r: correct_value(name, r))
    noise_fn = noise_fn or (lambda r: noise_value(name, r))
    in_group = [r for r in rows if r.group == group]
    correct = [correct_fn(r) for r in in_group if r.outcome == OUTCOME_CORRECT]
    noise: dict[str, list[float]] = {NOISE_NEGATIVE: [], NOISE_RUNNER_UP: []}
    for r in in_group:
        kind, value = noise_fn(r)
        noise[kind].append(value)
    all_noise = noise[NOISE_NEGATIVE] + noise[NOISE_RUNNER_UP]
    threshold = max(all_noise) if all_noise else None
    positives = sum(r.in_catalogue for r in in_group)
    passed = sum(threshold is None or value > threshold for value in correct)
    return SignalSummary(
        group=group, signal=name,
        lowest_correct=min(correct) if correct else None,
        noise_max={k: (max(v) if v else None) for k, v in noise.items()},
        noise_n={k: len(v) for k, v in noise.items()},
        threshold=threshold,
        recall=evaluate.Proportion(passed, positives),
    )


def _fmt(value: float | None) -> str:
    if value is None:
        return evaluate.NOT_AVAILABLE
    if math.isinf(value):
        return "inf"
    return f"{value:.4f}"


def _proportion(p: evaluate.Proportion) -> str:
    return f"{evaluate.format_proportion(p)} n={p.n}"


def gap_text(s: SignalSummary) -> str:
    """'gap' when the lowest correct value is above every noise value, else 'none'."""
    if s.lowest_correct is None:
        return evaluate.NOT_AVAILABLE
    if s.threshold is None or s.lowest_correct > s.threshold:
        return "gap"
    return "none"


def signal_table(rows: list[GroupRow]) -> list[str]:
    summaries = [summarise_signal(rows, g, name) for g in GROUPS for name in signal_names(g)]
    lines = [f"signals[{len(summaries)}]{{group,signal,lowest_correct,negatives_max,"
             f"runner_ups_max,gap,recall_no_noise}}:"]
    for s in summaries:
        neg = f"{_fmt(s.noise_max[NOISE_NEGATIVE])} n={s.noise_n[NOISE_NEGATIVE]}"
        run = f"{_fmt(s.noise_max[NOISE_RUNNER_UP])} n={s.noise_n[NOISE_RUNNER_UP]}"
        lines.append(f"  {s.group},{s.signal},{_fmt(s.lowest_correct)},{neg},{run},"
                     f"{gap_text(s)},{_proportion(s.recall)}")
    return lines


def distortion_table(rows: list[GroupRow]) -> list[str]:
    """Per group, signal and distortion: lowest correct and recall at the group threshold."""
    out = []
    for group in GROUPS:
        for name in signal_names(group):
            threshold = summarise_signal(rows, group, name).threshold
            in_group = [r for r in rows if r.group == group and r.in_catalogue]
            for distortion in evaluate.ordered_distortions(r.distortion for r in in_group):
                chosen = [r for r in in_group if r.distortion == distortion]
                values = [correct_value(name, r) for r in chosen if r.outcome == OUTCOME_CORRECT]
                passed = sum(threshold is None or v > threshold for v in values)
                lowest = min(values) if values else None
                out.append(f"  {group},{name},{distortion},{_fmt(lowest)},"
                           f"{_proportion(evaluate.Proportion(passed, len(chosen)))}")
    return [f"by_distortion[{len(out)}]{{group,signal,distortion,lowest_correct,"
            f"recall_no_noise}}:"] + out


def outcome_table(rows: list[GroupRow]) -> list[str]:
    counts = Counter((r.group, r.outcome) for r in rows)
    names = (OUTCOME_CORRECT, OUTCOME_WRONG_PLACE, OUTCOME_WRONG_FILM, OUTCOME_NONE,
             OUTCOME_NEGATIVE)
    lines = [f"outcomes[{len(GROUPS)}]{{group,{','.join(names)}}}:"]
    for g in GROUPS:
        lines.append(f"  {g}," + ",".join(str(counts[(g, n)]) for n in names))
    return lines


# ---------------------------------------------------------------------------
# Audio/video disagreements (from an evaluate CSV)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Disagreement:
    path: str
    distortion: str
    film_id: str
    in_catalogue: bool
    audio: tuple[str, float, float]   # film, start, confidence
    video: tuple[str, float, float]
    right: str                        # audio, video, neither, both_film


def _which_right(record: dict[str, str]) -> str:
    if record["in_catalogue"] != "true":
        return "neither"
    truth, start = record["film_id"], float(record["true_start"])
    def located(path):
        return (record[f"{path}_film"] == truth
                and abs(float(record[f"{path}_start_s"]) - start) <= evaluate.START_TOLERANCE_S)
    audio, video = located("audio"), located("video")
    if audio and video:
        return "both_film"
    return "audio" if audio else "video" if video else "neither"


def find_disagreements(records: list[dict[str, str]]) -> list[Disagreement]:
    """Clips where both paths named a film, but different films or starts > 2 s apart."""
    found = []
    for r in records:
        if not r["audio_film"] or not r["video_film"]:
            continue
        a = (r["audio_film"], float(r["audio_start_s"]), float(r["audio_confidence"]))
        v = (r["video_film"], float(r["video_start_s"]), float(r["video_confidence"]))
        if a[0] == v[0] and abs(a[1] - v[1]) <= evaluate.START_TOLERANCE_S:
            continue
        found.append(Disagreement(r["path"], r["distortion_type"], r["film_id"],
                                  r["in_catalogue"] == "true", a, v, _which_right(r)))
    return sorted(found, key=lambda d: d.path)


def _accepted(d: Disagreement) -> tuple[bool, bool]:
    return d.audio[2] >= CONFIDENCE_THRESHOLD, d.video[2] >= VIDEO_CONFIDENCE_THRESHOLD


def disagreement_table(found: list[Disagreement], full: bool) -> list[str]:
    counts = Counter((d.distortion, d.right, *_accepted(d)) for d in found)
    lines = [f"disagreements: {len(found)}",
             f"disagreement_counts[{len(counts)}]{{distortion,right,audio_accepted,"
             f"video_accepted,n}}:"]
    for (dist, right, aa, va), n in sorted(counts.items()):
        lines.append(f"  {dist},{right},{str(aa).lower()},{str(va).lower()},{n}")
    shown = [d for d in found if full or all(_accepted(d))]
    lines.append(f"disagreements_both_accepted[{len(shown)}]{{path,right,audio,video}}:"
                 if not full else f"disagreement_rows[{len(shown)}]{{path,right,audio,video}}:")
    for d in shown:
        lines.append(f"  {Path(d.path).name},{d.right},"
                     f"{d.audio[0]}@{d.audio[1]:.1f}/{d.audio[2]:.4f},"
                     f"{d.video[0]}@{d.video[1]:.1f}/{d.video[2]:.4f}")
    return lines


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


PASS_FIELDS = ("film", "start_s", "confidence", "hashable", "voting", "mode")
CSV_COLUMNS = (
    ("path", "film_id", "distortion_type", "in_catalogue", "group", "outcome")
    + tuple(f"{p}_{f}" for p in PASSES for f in PASS_FIELDS)
    + tuple(f"{p}_wc{w}" for p in PASSES for w in WINDOW_TOLERANCES)
)


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def to_csv_row(r: GroupRow) -> list[str]:
    cells = [r.path, r.film_id, r.distortion, str(r.in_catalogue).lower(), r.group, r.outcome]
    for p in r.passes:
        cells += [_cell(getattr(p, f)) for f in PASS_FIELDS]
    for p in r.passes:
        cells += [_cell(c) for c in (p.consistent or (None,) * len(WINDOW_TOLERANCES))]
    return cells


def _opt(text: str, parse=float):
    return None if text == "" else parse(text)


def from_csv_row(record: dict[str, str]) -> GroupRow:
    passes = []
    for p in PASSES:
        consistent = tuple(_opt(record[f"{p}_wc{w}"], int) for w in WINDOW_TOLERANCES)
        passes.append(PassResult(
            film=_opt(record[f"{p}_film"], str), start_s=_opt(record[f"{p}_start_s"]),
            confidence=float(record[f"{p}_confidence"]),
            hashable=_opt(record[f"{p}_hashable"], int), voting=_opt(record[f"{p}_voting"], int),
            mode=_opt(record[f"{p}_mode"], int),
            consistent=None if consistent[0] is None else consistent,
        ))
    return GroupRow(record["path"], record["film_id"], record["distortion_type"],
                    record["in_catalogue"] == "true", record["group"], record["outcome"],
                    tuple(passes))


def write_rows(rows: list[GroupRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(to_csv_row(r) for r in rows)


def read_rows(path: Path) -> list[GroupRow]:
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
            raise ValueError(f"{path} is not a fusion signals CSV (columns differ)")
        return [from_csv_row(record) for record in reader]


def write_disagreements(found: list[Disagreement], path: Path) -> None:
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["path", "distortion_type", "film_id", "in_catalogue", "right",
                         "audio_film", "audio_start_s", "audio_confidence",
                         "video_film", "video_start_s", "video_confidence"])
        for d in found:
            writer.writerow([d.path, d.distortion, d.film_id, str(d.in_catalogue).lower(),
                             d.right, *d.audio, *d.video])


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def measure_row(audio_conn, video_conn, row: evaluate.ManifestRow,
                source_audio: bool) -> list[GroupRow]:
    """Every pass of one clip on the groups it is eligible for.

    Audio needs a source with audio and a clip that gives hashes
    (evaluate.count_untested_audio); video needs a video stream.
    """
    out = []
    if source_audio:
        audio = decode_clip_audio(row.path)
        if audio is not None and clip_hashes(audio):
            passes = run_passes(lambda ex: audio_pass(audio_conn, audio, ex),
                                row.film_id, row.in_catalogue)
            out.append(_group_row(row, AUDIO_GROUP, passes))
    if media.has_video(row.path):
        portrait = evaluate.clip_is_portrait(row.path)
        passes = run_passes(lambda ex: video_pass(video_conn, row.path, ex, portrait),
                            row.film_id, row.in_catalogue)
        out.append(_group_row(row, PORTRAIT_GROUP if portrait else LANDSCAPE_GROUP, passes))
    return out


def _group_row(row: evaluate.ManifestRow, group: str, passes) -> GroupRow:
    return GroupRow(row.path.as_posix(), row.film_id, row.distortion_type, row.in_catalogue,
                    group, outcome(row, passes[0]), tuple(passes))


def measure(split: str, manifest: Path) -> list[GroupRow]:
    rows = evaluate.load_manifest(manifest, split)
    film_audio = evaluate.source_has_audio(r.film_id for r in rows)
    audio_conn, video_conn = open_db(DB_PATH), open_video_db(VIDEO_DB_PATH)
    out = []
    for number, row in enumerate(rows, start=1):
        print(f"[{number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        out += measure_row(audio_conn, video_conn, row, film_audio[row.film_id])
    return out


def newest_queries_csv(split: str, reports: Path = evaluate.REPORTS_DIR) -> Path | None:
    found = sorted(reports.glob(f"*_{split}_queries.csv"))
    return found[-1] if found else None


def report(rows: list[GroupRow], signals_csv: Path, queries_csv: Path | None,
           split: str, full: bool) -> str:
    lines = [f"fusion_signals: split={split} clips={len({r.path for r in rows})} "
             f"group_rows={len(rows)}"]
    lines += outcome_table(rows)
    lines += signal_table(rows)
    if full:
        lines += distortion_table(rows)
    if queries_csv is None:
        lines.append("disagreements: n/a (no queries CSV)")
    else:
        with queries_csv.open(newline="") as fh:
            lines += disagreement_table(find_disagreements(list(csv.DictReader(fh))), full)
        lines.append(f"queries_csv: {queries_csv.as_posix()}")
    lines += [f"signals_csv: {signals_csv.as_posix()}", "help[2]:",
              f"  Run `scripts/measure_fusion_signals.py --from-csv {signals_csv.as_posix()} --full`",
              "  Run `sceneit evaluate --split dev`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=["dev"])
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    parser.add_argument("--from-csv", type=Path, default=None)
    parser.add_argument("--disagreements", type=Path, default=None)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="no randomness; recorded only")
    args = parser.parse_args(argv)
    queries_csv = args.disagreements or newest_queries_csv(args.split)
    try:
        if args.from_csv is not None:
            rows, signals_csv = read_rows(args.from_csv), args.from_csv
        else:
            stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
            signals_csv = evaluate.REPORTS_DIR / f"{stamp}{SIGNALS_SUFFIX}"
            rows = measure(args.split, args.manifest)
            write_rows(rows, signals_csv)
        disagreements_csv = signals_csv.with_name(
            signals_csv.name.replace(SIGNALS_SUFFIX, DISAGREE_SUFFIX))
        if queries_csv is not None and not disagreements_csv.exists():
            with queries_csv.open(newline="") as fh:
                found = find_disagreements(list(csv.DictReader(fh)))
            write_disagreements(found, disagreements_csv)
        print(report(rows, signals_csv, queries_csv, args.split, args.full), end="")
    except (OSError, ValueError, KeyError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Run `scripts/measure_fusion_signals.py --split dev` "
              "or pass --from-csv <signals_csv>")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
