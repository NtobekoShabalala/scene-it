#!/usr/bin/env python3
"""Step F0c: other-film distinctiveness and line validity (measure only).

Run from the project root (about 45 min: three audio and three video passes):

    caffeinate -i .venv/bin/python scripts/measure_line_signals.py --split dev \\
        --f0-csv reports/2026-11-29_1113_fusion_signals.csv

    .venv/bin/python scripts/measure_line_signals.py \\
        --from-csv reports/<stamp>_f0c_signals.csv --f0-csv <f0_csv>

The second form rebuilds the summary with no queries. --full adds every pair.

Passes, voting frames, correct and noise samples are F0's (see
measure_fusion_signals). Per video pass, with `other` = index frames a voting
frame matched in films other than the film named (from the pass's own
lookup, so excluded films are not counted):

- other_films: Σ over voting frames of 1 / (1 + other) ÷ hashable frames.
  Matches inside the named film cost nothing (felix repeats itself).
- other_films_clustered: the same weights, but each single-linkage cluster of
  voting frames (measure_frame_signals.cluster_labels) adds only its best
  frame's weight, ÷ hashable frames.
- conf and distinct_frames (F0b) for comparison.

line_valid (audio and video): the fitted line keeps the clip inside the named
film: start ≥ −OFFSET_BIN_S and start + speed × clip duration ≤ film duration
+ OFFSET_BIN_S. Clip duration: video frames ÷ VIDEO_FPS, audio samples ÷
SAMPLE_RATE_HZ; film duration: ffprobe of the raw file.

Each video signal is reported as is ("raw") and with invalid lines rejected
("valid": value 0), in F0's format, with pairs, the samples that set each
threshold, and a cross-film check (fit on one negative film's noise plus all
runner-ups, test on the other film's negatives). If nothing has a gap that
holds both ways, a fallback is printed: portrait recall per distortion at
FALLBACK_MARGIN × the highest noise.
"""
from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_frame_signals as fb  # noqa: E402  (sibling script)
import measure_fusion_signals as f0  # noqa: E402

from sceneit import evaluate, media  # noqa: E402
from sceneit.fingerprint import clip_hashes, decode_clip_audio  # noqa: E402
from sceneit.index import DB_PATH, open_db  # noqa: E402
from sceneit.ingest import film_duration, raw_film_path  # noqa: E402
from sceneit.video_index import (VIDEO_DB_PATH, open_video_db,  # noqa: E402
                                 result_from_lookup, video_lookup)
from sceneit.voting import OFFSET_BIN_S  # noqa: E402

VIDEO_SIGNALS = ("conf", "distinct_frames", "other_films", "other_films_clustered")
MODES = ("raw", "valid")
GROUPS = (f0.AUDIO_GROUP, f0.LANDSCAPE_GROUP, f0.PORTRAIT_GROUP)

# Fallback threshold = this × the highest noise value. Set by the task.
FALLBACK_MARGIN = 1.5

SIGNALS_SUFFIX = "_f0c_signals.csv"


# ---------------------------------------------------------------------------
# Measures (pure)
# ---------------------------------------------------------------------------


def line_valid(start_s: float, speed: float, clip_s: float, film_s: float,
               tolerance_s: float = OFFSET_BIN_S) -> bool:
    """The line film_time = start + speed × t keeps t in [0, clip_s] inside the film."""
    return start_s >= -tolerance_s and start_s + speed * clip_s <= film_s + tolerance_s


def other_weights(other_counts: list[int]) -> list[float]:
    return [1.0 / (1 + c) for c in other_counts]


def other_films_score(other_counts: list[int], hashable: int) -> float:
    """Σ 1 / (1 + other-film index frames) over voting frames ÷ hashable frames."""
    return sum(other_weights(other_counts)) / hashable if hashable else 0.0


def clustered_score(other_counts: list[int], labels: list[int], hashable: int) -> float:
    """other_films_score with each cluster counted once, at its best frame's weight."""
    assert len(other_counts) == len(labels), (len(other_counts), len(labels))
    best: dict[int, float] = {}
    for label, weight in zip(labels, other_weights(other_counts)):
        best[label] = max(best.get(label, 0.0), weight)
    return sum(best.values()) / hashable if hashable else 0.0


def margin_threshold(noise_max: float, margin: float = FALLBACK_MARGIN) -> float:
    return margin * noise_max


# ---------------------------------------------------------------------------
# Passes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LinePass:
    """One pass: the line, its validity and (video) the F0c measures."""

    film: str | None
    start_s: float | None
    speed: float | None
    confidence: float
    clip_s: float | None = None
    film_s: float | None = None
    valid: bool | None = None          # None without a film
    hashable: int | None = None        # video only, below
    distinct_frames: float | None = None
    other_films: float | None = None
    other_films_clustered: float | None = None


EMPTY_LINE_PASS = LinePass(None, None, None, 0.0)


class FilmDurations:
    """ffprobe duration of each raw film, probed once."""

    def __init__(self) -> None:
        self._seconds: dict[str, float] = {}

    def __call__(self, film_id: str) -> float:
        if film_id not in self._seconds:
            self._seconds[film_id] = film_duration(raw_film_path(film_id))
        return self._seconds[film_id]


def with_line(film, start_s, speed, confidence, clip_s, durations, **video) -> LinePass:
    film_s = durations(film)
    return LinePass(film, start_s, speed, confidence, clip_s, film_s,
                    line_valid(start_s, speed, clip_s, film_s), **video)


def video_line_pass(conn, clip: Path, frames: fb.ClipFrames, clip_s: float, durations,
                    exclude: frozenset[str]) -> LinePass:
    lookup = video_lookup(conn, clip, exclude)
    assert lookup.hashable == len(frames.hash_of), (clip, lookup.hashable)
    result = result_from_lookup(lookup)
    if result is None or result.film_id is None:
        return LinePass(None, None, None, 0.0, clip_s, hashable=lookup.hashable)
    _, votes = fb.voting_frames(lookup)
    other = [v.other_frames for v in votes]
    labels = fb.cluster_labels([frames.hash_of[v.frame] for v in votes])
    hashable = lookup.hashable
    return with_line(
        result.film_id, result.start_s, result.speed, result.confidence, clip_s, durations,
        hashable=hashable,
        distinct_frames=fb.distinct_score([v.index_frames for v in votes], hashable),
        other_films=other_films_score(other, hashable),
        other_films_clustered=clustered_score(other, labels, hashable),
    )


def audio_line_pass(conn, audio, clip_s: float, durations,
                    exclude: frozenset[str]) -> LinePass:
    p = f0.audio_pass(conn, audio, exclude)
    if p.film is None:
        return LinePass(None, None, None, 0.0, clip_s)
    return with_line(p.film, p.start_s, p.speed, p.confidence, clip_s, durations)


def as_line_pass(p) -> LinePass:
    """run_passes returns F0's EMPTY_PASS for a skipped pass."""
    return p if isinstance(p, LinePass) else EMPTY_LINE_PASS


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineRow:
    path: str
    film_id: str
    distortion: str
    in_catalogue: bool
    group: str
    outcome: str
    passes: tuple[LinePass, LinePass, LinePass]


def _row(row: evaluate.ManifestRow, group: str, query) -> LineRow:
    passes = tuple(as_line_pass(p) for p in f0.run_passes(query, row.film_id, row.in_catalogue))
    return LineRow(row.path.as_posix(), row.film_id, row.distortion_type, row.in_catalogue,
                   group, f0.outcome(row, passes[0]), passes)


def measure_clip(audio_conn, video_conn, row: evaluate.ManifestRow, source_audio: bool,
                 durations) -> list[LineRow]:
    """Every pass of one clip on each group it is eligible for (as F0)."""
    out = []
    if source_audio:
        audio = decode_clip_audio(row.path)
        if audio is not None and clip_hashes(audio):
            clip_s = len(audio.samples) / media.SAMPLE_RATE_HZ
            out.append(_row(row, f0.AUDIO_GROUP, lambda ex: audio_line_pass(
                audio_conn, audio, clip_s, durations, ex)))
    if media.has_video(row.path):
        frames = fb.decode_clip_frames(row.path)
        clip_s = len(frames.frames) / media.VIDEO_FPS
        group = (f0.PORTRAIT_GROUP if evaluate.clip_is_portrait(row.path)
                 else f0.LANDSCAPE_GROUP)
        out.append(_row(row, group, lambda ex: video_line_pass(
            video_conn, row.path, frames, clip_s, durations, ex)))
    return out


def measure(split: str, manifest: Path) -> list[LineRow]:
    rows = evaluate.load_manifest(manifest, split)
    film_audio = evaluate.source_has_audio(r.film_id for r in rows)
    audio_conn, video_conn = open_db(DB_PATH), open_video_db(VIDEO_DB_PATH)
    durations = FilmDurations()
    out = []
    for number, row in enumerate(rows, start=1):
        print(f"[{number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        out += measure_clip(audio_conn, video_conn, row, film_audio[row.film_id], durations)
    return out


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------


def signal_value(name: str, p: LinePass, mode: str = "raw") -> float:
    """A signal's value for one pass; 0 without a film, or for an invalid line in 'valid'."""
    if p.film is None or (mode == "valid" and p.valid is False):
        return 0.0
    if name == "conf":
        return p.confidence
    return float(getattr(p, name))


def valuer(mode: str):
    return lambda name, p: signal_value(name, p, mode)


def summary(rows: list[LineRow], group: str, name: str, mode: str) -> f0.SignalSummary:
    value = valuer(mode)
    s = f0.summarise_signal(
        rows, group, name,
        correct_fn=lambda r: value(name, r.passes[0]),
        noise_fn=lambda r: (fb.noise_pass(r)[0], value(name, fb.noise_pass(r)[1])))
    return s


def summary_line(s: f0.SignalSummary, mode: str) -> str:
    return fb.summary_line(s).replace(f"  {s.group},{s.signal},",
                                      f"  {s.group},{mode},{s.signal},", 1)


def single_cross_film(rows: list[LineRow], group: str, name: str, mode: str) -> list[str]:
    """Threshold = highest noise among one film's negatives plus all runner-ups."""
    value = valuer(mode)
    in_group = [r for r in rows if r.group == group]
    correct = [value(name, r.passes[0]) for r in in_group if r.outcome == f0.OUTCOME_CORRECT]
    positives = sum(r.in_catalogue for r in in_group)
    lines = []
    for fit_film, test_film in (fb.NEGATIVE_FILMS, fb.NEGATIVE_FILMS[::-1]):
        noise = [value(name, fb.noise_pass(r)[1]) for r in in_group
                 if r.in_catalogue or r.film_id == fit_film]
        t = max(noise, default=fb.NO_LIMIT)
        tested = [r for r in in_group if r.film_id == test_film]
        through = sum(value(name, r.passes[0]) > t for r in tested)
        recall = evaluate.Proportion(sum(v > t for v in correct), positives)
        lines.append(f"  {group},{mode},{name},{fit_film},{fb._threshold(t)},"
                     f"{f0._proportion(recall)},{test_film},"
                     f"{f0._proportion(evaluate.Proportion(through, len(tested)))}")
    return lines


def holds_both_ways(cross_lines: list[str]) -> bool:
    """True when no test film's negative got through in either direction."""
    return all(line.rsplit(",", 1)[1].startswith("0.000[") for line in cross_lines)


def best_pair(rows: list[LineRow], group: str, mode: str):
    value = valuer(mode)
    results = [fb.pair_gap(a, b, *fb.pair_inputs(rows, group, a, b, value=value))
               for a, b in combinations(VIDEO_SIGNALS, 2)]
    return max(results, key=lambda p: p.recalled), results


# ---------------------------------------------------------------------------
# line_valid table
# ---------------------------------------------------------------------------


def validity_table(rows: list[LineRow]) -> list[str]:
    """Per group: correct, negatives and runner-ups whose line is invalid (k/n)."""
    lines = [f"line_invalid[{len(GROUPS)}]{{group,correct,negatives,runner_ups}}:"]
    failing_correct = []
    for group in GROUPS:
        in_group = [r for r in rows if r.group == group]
        samples = {
            "correct": [(r, r.passes[0]) for r in in_group if r.outcome == f0.OUTCOME_CORRECT],
            f0.NOISE_NEGATIVE: [(r, r.passes[0]) for r in in_group if not r.in_catalogue],
            f0.NOISE_RUNNER_UP: [(r, r.passes[1]) for r in in_group if r.in_catalogue],
        }
        cells = []
        for kind, pairs in samples.items():
            judged = [(r, p) for r, p in pairs if p.valid is not None]
            bad = [(r, p) for r, p in judged if p.valid is False]
            cells.append(f0._proportion(evaluate.Proportion(len(bad), len(judged))))
            if kind == "correct":
                failing_correct += [(group, r, p) for r, p in bad]
        lines.append(f"  {group},{','.join(cells)}")
    lines.append(f"invalid_correct[{len(failing_correct)}]{{group,clip,start_s,speed,"
                 f"clip_s,film_s}}:")
    lines += [f"  {g},{Path(r.path).name},{p.start_s:.3f},{p.speed:.5f},{p.clip_s:.1f},"
              f"{p.film_s:.1f}" for g, r, p in failing_correct]
    return lines


# ---------------------------------------------------------------------------
# Fallback
# ---------------------------------------------------------------------------


def fallback_table(rows: list[LineRow], name: str, mode: str,
                   group: str = f0.PORTRAIT_GROUP) -> list[str]:
    """Recall per distortion at FALLBACK_MARGIN × the highest noise (n + Wilson)."""
    s = summary(rows, group, name, mode)
    threshold = margin_threshold(s.threshold or 0.0)
    value = valuer(mode)
    in_group = [r for r in rows if r.group == group and r.in_catalogue]
    lines = []
    for distortion in evaluate.ordered_distortions(r.distortion for r in in_group) + ["all"]:
        chosen = [r for r in in_group if distortion in ("all", r.distortion)]
        passed = sum(r.outcome == f0.OUTCOME_CORRECT and value(name, r.passes[0]) > threshold
                     for r in chosen)
        lines.append(f"  {group},{mode},{name},{f0._fmt(threshold)},{distortion},"
                     f"{f0._proportion(evaluate.Proportion(passed, len(chosen)))}")
    return lines


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


PASS_FIELDS = ("film", "start_s", "speed", "confidence", "clip_s", "film_s", "valid",
               "hashable", "distinct_frames", "other_films", "other_films_clustered")


def _parse_bool(text: str) -> bool:
    return text == "true"


PASS_PARSE = (str, float, float, float, float, float, _parse_bool, int, float, float, float)
CSV_COLUMNS = (("path", "film_id", "distortion_type", "in_catalogue", "group", "outcome")
               + tuple(f"{p}_{f}" for p in f0.PASSES for f in PASS_FIELDS))


def _cell(value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return f0._cell(value)


def to_csv_row(r: LineRow) -> list[str]:
    cells = [r.path, r.film_id, r.distortion, str(r.in_catalogue).lower(), r.group, r.outcome]
    for p in r.passes:
        cells += [_cell(getattr(p, name)) for name in PASS_FIELDS]
    return cells


def from_csv_row(record: dict[str, str]) -> LineRow:
    passes = []
    for prefix in f0.PASSES:
        values = {name: f0._opt(record[f"{prefix}_{name}"], parse)
                  for name, parse in zip(PASS_FIELDS, PASS_PARSE)}
        values["confidence"] = values["confidence"] or 0.0
        passes.append(LinePass(**values))
    return LineRow(record["path"], record["film_id"], record["distortion_type"],
                   record["in_catalogue"] == "true", record["group"], record["outcome"],
                   tuple(passes))


def write_rows(rows: list[LineRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(to_csv_row(r) for r in rows)


def read_rows(path: Path) -> list[LineRow]:
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
            raise ValueError(f"{path} is not an F0c signals CSV (columns differ)")
        return [from_csv_row(record) for record in reader]


def p0_check(rows: list[LineRow], f0_rows: list[f0.GroupRow]) -> str:
    """'k/n': rows whose P0 film and confidence equal the F0 CSV's."""
    by_key = {(r.path, r.group): r for r in f0_rows}
    same = sum(
        (key := (r.path, r.group)) in by_key
        and by_key[key].passes[0].film == r.passes[0].film
        and f0._cell(by_key[key].passes[0].confidence) == f0._cell(r.passes[0].confidence)
        for r in rows)
    return f"{same}/{len(rows)}"


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


VIDEO_GROUPS = (f0.LANDSCAPE_GROUP, f0.PORTRAIT_GROUP)
SIGNAL_HEAD = "{group,mode,signal,lowest_correct,negatives_max,runner_ups_max,gap,recall_no_noise}:"
PAIR_HEAD = "{group,mode,pair,t_a,t_b,gap,recall_no_noise,set_t_a,set_t_b}:"
CROSS_HEAD = "{group,mode,signal,fit_on,t,recall,test_film,test_through}:"
PAIR_CROSS_HEAD = "{group,pair,fit_on,t_a,t_b,recall,test_film,test_through}:"


def _signal_section(rows):
    summaries = [(summary(rows, g, s, m), m) for g in VIDEO_GROUPS for m in MODES
                 for s in VIDEO_SIGNALS]
    lines = [f"signals[{len(summaries)}]{SIGNAL_HEAD}"]
    lines += [summary_line(s, m) for s, m in summaries]
    return lines, summaries


def _best_single(summaries, group: str, mode: str) -> f0.SignalSummary:
    chosen = [s for s, m in summaries if s.group == group and m == mode]
    return max(chosen, key=lambda s: s.recall.k)


def report(rows: list[LineRow], f0_rows: list[f0.GroupRow], signals_csv: Path,
           full: bool) -> str:
    lines = [f"f0c_signals: group_rows={len(rows)} signals_csv={signals_csv.as_posix()}",
             f"p0_matches_f0: {p0_check(rows, f0_rows)}"]
    lines += validity_table(rows)
    section, summaries = _signal_section(rows)
    lines += section
    pairs = {(g, m): best_pair(rows, g, m) for g in VIDEO_GROUPS for m in MODES}
    lines.append(f"best_pairs[{len(pairs)}]{PAIR_HEAD}")
    lines += [fb.pair_line(g, best).replace(f"  {g},", f"  {g},{m},", 1)
              for (g, m), (best, _) in pairs.items()]
    single_cross, pair_cross, robust = [], [], False
    for g in VIDEO_GROUPS:
        for m in MODES:
            best = _best_single(summaries, g, m)
            found = single_cross_film(rows, g, best.signal, m)
            single_cross += found
            robust |= g == f0.PORTRAIT_GROUP and f0.gap_text(best) == "gap" and holds_both_ways(found)
            pair = pairs[(g, m)][0]
            found = fb.cross_film(rows, g, pair, valuer(m), f"{m}:{pair.a}+{pair.b}")
            pair_cross += found
            robust |= g == f0.PORTRAIT_GROUP and pair.gap and holds_both_ways(found)
    lines.append(f"cross_film_single[{len(single_cross)}]{CROSS_HEAD}")
    lines += single_cross
    lines.append(f"cross_film_pairs[{len(pair_cross)}]{PAIR_CROSS_HEAD}")
    lines += pair_cross
    lines.append(f"portrait_gap_holds_across_films: {str(robust).lower()}")
    if not robust:
        best_valid = _best_single(summaries, f0.PORTRAIT_GROUP, "valid").signal
        table = fallback_table(rows, "conf", "raw") + fallback_table(rows, best_valid, "valid")
        lines.append(f"fallback[{len(table)}]{{group,mode,signal,threshold,distortion,recall}}:")
        lines += table
    if full:
        every = [(g, m, p) for (g, m), (_, ps) in pairs.items() for p in ps]
        lines.append(f"pairs[{len(every)}]{PAIR_HEAD}")
        lines += [fb.pair_line(g, p).replace(f"  {g},", f"  {g},{m},", 1) for g, m, p in every]
    lines += ["help[1]:",
              f"  Run `scripts/measure_line_signals.py --from-csv {signals_csv.as_posix()} "
              "--f0-csv <f0_csv> --full`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev", choices=["dev"])
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    parser.add_argument("--f0-csv", type=Path, required=True)
    parser.add_argument("--from-csv", type=Path, default=None)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args(argv)
    try:
        f0_rows = f0.read_rows(args.f0_csv)
        if args.from_csv is not None:
            rows, signals_csv = read_rows(args.from_csv), args.from_csv
        else:
            stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
            signals_csv = evaluate.REPORTS_DIR / f"{stamp}{SIGNALS_SUFFIX}"
            rows = measure(args.split, args.manifest)
            write_rows(rows, signals_csv)
        print(report(rows, f0_rows, signals_csv, args.full), end="")
    except (OSError, ValueError, KeyError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Run `scripts/measure_line_signals.py --split dev --f0-csv <f0_csv>`")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
