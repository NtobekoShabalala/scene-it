#!/usr/bin/env python3
"""Step F0b: frame-level signals for video matches (measure only).

Run from the project root (about 20–25 min: three video passes per clip):

    caffeinate -i .venv/bin/python scripts/measure_frame_signals.py --split dev \\
        --f0-csv reports/2026-11-29_1113_fusion_signals.csv

    .venv/bin/python scripts/measure_frame_signals.py \\
        --from-csv reports/<stamp>_f0b_signals.csv --f0-csv <f0_csv>

The second form rebuilds the summary with no queries and no frame dump.
--full adds per-distortion rows and every signal pair.

Passes are F0's (measure_fusion_signals.run_passes): in catalogue P0 normal,
P1 without the true film, P2 without it and P1's film; negatives P0, then P1
without P0's film. Voting frames are F0's: query frames with a match of the
winning film within voting.REFIT_RESIDUAL_S of the line. Per pass:

- distinct_films: Σ over voting frames of 1 / (distinct films the frame's
  hash matched) ÷ hashable frames. distinct_frames: the same with distinct
  index frames (film, frame) matched. Neighbours come from the pass's own
  lookup, so an excluded film is not counted.
- clusters: single-linkage clusters of the voting frames' query hashes
  (Hamming ≤ video_index.HAMMING_MAX); clusters_frac: clusters ÷ hashable.
- detail: median over voting frames of the standard deviation of the 32×32
  luma grid the hash is built from (video_fingerprint.to_hash_grid), the
  same quantity the flatness check uses. A portrait query is already the
  9:16 crop, so the whole query frame is the matched query window.
- conf: the pass's confidence, as in F0.

From the F0 CSV (no re-query): ratio_floor<f>, F0's best ÷ runner-up counted
only when the best confidence is at least f (0 below it).

Report per signal in F0's format, the best signal pair per group (both
values strictly above their thresholds, no noise through), the noise
samples that set each threshold, and a cross-film check: thresholds fitted
on one negative film's noise (plus all runner-ups) tested on the other's.
A fresh run also saves the frames behind the five worst portrait noise
matches and the five weakest correct ones to reports/<stamp>_f0b_frames/.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_fusion_signals as f0  # noqa: E402  (sibling script)

from sceneit import evaluate, media  # noqa: E402
from sceneit.index import NO_EXCLUSION  # noqa: E402
from sceneit.ingest import raw_film_path  # noqa: E402
from sceneit.video_fingerprint import (frame_hashes, hamming, luma,  # noqa: E402
                                       to_hash_grid, window_boxes)
from sceneit.video_index import (HAMMING_MAX, VIDEO_DB_PATH, open_video_db,  # noqa: E402
                                 result_from_lookup, video_lookup)

VIDEO_GROUPS = (f0.LANDSCAPE_GROUP, f0.PORTRAIT_GROUP)
FRAME_SIGNALS = ("conf", "distinct_films", "distinct_frames", "clusters",
                 "clusters_frac", "detail")

# Confidence floors for ratio_floor<f>. Chosen to span each path's range
# around today's placeholder thresholds (audio 0.005, video 0.1); not tuned.
RATIO_FLOORS = {
    f0.AUDIO_GROUP: (0.002, 0.005, 0.01),
    f0.LANDSCAPE_GROUP: (0.05, 0.10, 0.15, 0.20),
    f0.PORTRAIT_GROUP: (0.05, 0.10, 0.15, 0.20),
}

# Frame dumps: this many of the worst noise and of the weakest correct
# portrait matches. Set by the task.
DUMP_CASES = 5

# The two dev negative films, for the cross-film check.
NEGATIVE_FILMS = ("gertie_the_dinosaur", "caminandes_llamigos")

SIGNALS_SUFFIX = "_f0b_signals.csv"
FRAMES_SUFFIX = "_f0b_frames"
NO_LIMIT = -math.inf


# ---------------------------------------------------------------------------
# Per-frame measures (pure)
# ---------------------------------------------------------------------------


def grid_detail(frame_rgb: np.ndarray) -> float:
    """Standard deviation of the frame's 32×32 hash-grid luma."""
    return float(np.std(to_hash_grid(luma(frame_rgb))))


def cluster_count(hashes: list[int], max_distance: int = HAMMING_MAX) -> int:
    """Single-linkage clusters: hashes within max_distance are joined (union-find)."""
    return len(set(cluster_labels(hashes, max_distance)))


def cluster_labels(hashes: list[int], max_distance: int = HAMMING_MAX) -> list[int]:
    """Cluster label per hash (single linkage, union-find); equal labels = one cluster."""
    parent = list(range(len(hashes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in combinations(range(len(hashes)), 2):
        if hamming(hashes[i], hashes[j]) <= max_distance:
            parent[root(i)] = root(j)
    return [root(i) for i in range(len(hashes))]


def distinct_score(counts: list[int], hashable: int) -> float:
    """Σ 1 / count over voting frames, ÷ hashable frames (0 without frames)."""
    if not hashable:
        return 0.0
    assert all(c >= 1 for c in counts), counts
    return sum(1.0 / c for c in counts) / hashable


# ---------------------------------------------------------------------------
# One pass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FramePass:
    """One video pass with F0b's per-frame measures (0 without a film)."""

    film: str | None
    start_s: float | None
    confidence: float
    hashable: int = 0
    voting: int = 0
    distinct_films: float = 0.0
    distinct_frames: float = 0.0
    clusters: int = 0
    detail: float = 0.0
    nbr_frames_median: float | None = None
    nbr_films_median: float | None = None


@dataclass(frozen=True)
class ClipFrames:
    """The clip's frames decoded once: hash and grid detail per hashable frame."""

    frames: list[np.ndarray]
    hash_of: dict[int, int]       # query frame number → full-frame hash
    detail_of: dict[int, float]


def decode_clip_frames(clip: Path) -> ClipFrames:
    frames = list(media.video_frames(clip))
    hash_of, detail_of = {}, {}
    for number, frame in enumerate(frames):
        hashes = frame_hashes(frame, with_windows=False)
        if hashes:
            hash_of[number] = hashes[0][1]
            detail_of[number] = grid_detail(frame)
    return ClipFrames(frames, hash_of, detail_of)


@dataclass(frozen=True)
class VotingFrame:
    """One voting query frame: its neighbour counts and the winning film's matches."""

    frame: int
    index_frames: int                     # distinct (film, frame) matched
    films: int                            # distinct films matched
    matched: tuple[tuple[int, tuple[int, ...]], ...]  # (film frame, windows) on the line
    other_frames: int = 0                 # index frames matched in films other than the winner


def voting_frames(lookup) -> tuple[str | None, list[VotingFrame]]:
    """(winning film, voting frames in order) of a lookup."""
    chosen = f0.voting_matches(lookup)
    if not chosen:
        return None, []
    m = lookup.matches
    winner = int(m.film_index[chosen[0]])
    film = m.film_ids[winner]
    out = []
    for frame in sorted({int(m.voter_id[i]) for i in chosen}):
        mine = m.voter_id == frame
        on_line = tuple((int(round(m.film_time_s[i] * media.VIDEO_FPS)), lookup.windows[i])
                        for i in chosen if int(m.voter_id[i]) == frame)
        out.append(VotingFrame(frame, int(mine.sum()),
                               len(np.unique(m.film_index[mine])), on_line,
                               int((mine & (m.film_index != winner)).sum())))
    return film, out


def frame_pass(conn, clip: Path, frames: ClipFrames, exclude: frozenset[str]) -> FramePass:
    lookup = video_lookup(conn, clip, exclude)
    assert lookup.hashable == len(frames.hash_of), (clip, lookup.hashable)
    result = result_from_lookup(conn, lookup)
    if result is None or result.film_id is None:
        return FramePass(None, None, 0.0, lookup.hashable)
    _, votes = voting_frames(lookup)
    return measures(result.film_id, result.start_s, result.confidence, lookup.hashable,
                    votes, frames)


def measures(film, start_s, confidence, hashable, votes: list[VotingFrame],
             frames: ClipFrames) -> FramePass:
    """FramePass from the voting frames of one pass."""
    for v in votes:
        assert v.frame in frames.hash_of, v.frame
    details = [frames.detail_of[v.frame] for v in votes]
    return FramePass(
        film=film, start_s=start_s, confidence=confidence, hashable=hashable,
        voting=len(votes),
        distinct_films=distinct_score([v.films for v in votes], hashable),
        distinct_frames=distinct_score([v.index_frames for v in votes], hashable),
        clusters=cluster_count([frames.hash_of[v.frame] for v in votes]),
        detail=statistics.median(details) if details else 0.0,
        nbr_frames_median=statistics.median(v.index_frames for v in votes) if votes else None,
        nbr_films_median=statistics.median(v.films for v in votes) if votes else None,
    )


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrameRow:
    path: str
    film_id: str
    distortion: str
    in_catalogue: bool
    group: str
    outcome: str
    passes: tuple[FramePass, FramePass, FramePass]


def frame_value(name: str, p: FramePass) -> float:
    if name == "conf":
        return p.confidence
    if name == "clusters_frac":
        return p.clusters / p.hashable if p.hashable else 0.0
    return float(getattr(p, name))


def noise_pass(r) -> tuple[str, object]:
    """(noise kind, pass): a negative's P0 or an in-catalogue clip's P1."""
    if not r.in_catalogue:
        return f0.NOISE_NEGATIVE, r.passes[0]
    return f0.NOISE_RUNNER_UP, r.passes[1]


def frame_summary(rows: list[FrameRow], group: str, name: str) -> f0.SignalSummary:
    return f0.summarise_signal(
        rows, group, name,
        correct_fn=lambda r: frame_value(name, r.passes[0]),
        noise_fn=lambda r: (noise_pass(r)[0], frame_value(name, noise_pass(r)[1])))


def floor_ratio(best, runner_up, floor: float) -> float:
    """F0's best ÷ runner-up when best.confidence ≥ floor, else 0 (rejected)."""
    if best.confidence < floor:
        return 0.0
    return f0.ratio(best.confidence, runner_up.confidence)


def floor_summary(rows: list[f0.GroupRow], group: str, floor: float) -> f0.SignalSummary:
    def noise(r):
        p0, p1, p2 = r.passes
        if not r.in_catalogue:
            return f0.NOISE_NEGATIVE, floor_ratio(p0, p1, floor)
        return f0.NOISE_RUNNER_UP, floor_ratio(p1, p2, floor)
    return f0.summarise_signal(
        rows, group, f"ratio_floor{floor:g}",
        correct_fn=lambda r: floor_ratio(r.passes[0], r.passes[1], floor), noise_fn=noise)


def summary_line(s: f0.SignalSummary) -> str:
    neg = f"{f0._fmt(s.noise_max[f0.NOISE_NEGATIVE])} n={s.noise_n[f0.NOISE_NEGATIVE]}"
    run = f"{f0._fmt(s.noise_max[f0.NOISE_RUNNER_UP])} n={s.noise_n[f0.NOISE_RUNNER_UP]}"
    return (f"  {s.group},{s.signal},{f0._fmt(s.lowest_correct)},{neg},{run},"
            f"{f0.gap_text(s)},{f0._proportion(s.recall)}")


# ---------------------------------------------------------------------------
# Pairs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NoiseSample:
    label: str        # clip name and pass
    film: str | None
    a: float
    b: float


@dataclass(frozen=True)
class PairResult:
    a: str
    b: str
    t_a: float
    t_b: float
    recalled: int
    correct: int
    positives: int
    setters_a: tuple[NoiseSample, ...] = field(default_factory=tuple)
    setters_b: tuple[NoiseSample, ...] = field(default_factory=tuple)

    @property
    def gap(self) -> bool:
        return self.correct > 0 and self.recalled == self.correct


def pair_gap(name_a: str, name_b: str, correct: list[tuple[float, float]],
             noise: list[NoiseSample], positives: int) -> PairResult:
    """Best recall with no noise through, accepting only a > t_a and b > t_b.

    t_a runs over NO_LIMIT and every noise value of a; t_b is then the highest
    b among the noise samples still above t_a. The first best t_a wins.
    """
    best = None
    for t_a in [NO_LIMIT] + sorted({n.a for n in noise}):
        left = [n for n in noise if n.a > t_a]
        t_b = max((n.b for n in left), default=NO_LIMIT)
        recalled = sum(a > t_a and b > t_b for a, b in correct)
        if best is None or recalled > best[0]:
            best = (recalled, t_a, t_b, left)
    recalled, t_a, t_b, left = best
    return PairResult(
        name_a, name_b, t_a, t_b, recalled, len(correct), positives,
        setters_a=tuple(n for n in noise if n.a == t_a),
        setters_b=tuple(n for n in left if n.b == t_b),
    )


def _label(r, kind: str) -> str:
    return f"{Path(r.path).name}:{'P0' if kind == f0.NOISE_NEGATIVE else 'P1'}"


def pair_inputs(rows, group: str, a: str, b: str, keep=lambda r: True, value=None):
    """(correct (a, b) values, noise samples, positives) for one group.

    value(name, pass) -> float; frame_value by default (F0c passes its own).
    """
    value = value or frame_value
    in_group = [r for r in rows if r.group == group]
    correct = [(value(a, r.passes[0]), value(b, r.passes[0]))
               for r in in_group if r.outcome == f0.OUTCOME_CORRECT]
    noise = []
    for r in in_group:
        if not keep(r):
            continue
        kind, p = noise_pass(r)
        noise.append(NoiseSample(_label(r, kind), p.film, value(a, p), value(b, p)))
    return correct, noise, sum(r.in_catalogue for r in in_group)


def best_pair(rows: list[FrameRow], group: str) -> tuple[PairResult, list[PairResult]]:
    results = [pair_gap(a, b, *pair_inputs(rows, group, a, b))
               for a, b in combinations(FRAME_SIGNALS, 2)]
    return max(results, key=lambda p: p.recalled), results


def cross_film(rows, group: str, pair: PairResult, value=None,
               name: str | None = None) -> list[str]:
    """Fit the pair on one negative film's noise plus all runner-ups; test on the other.

    value as in pair_inputs; name labels the pair (default 'a+b').
    """
    value = value or frame_value
    name = name or f"{pair.a}+{pair.b}"
    lines = []
    for fit_film, test_film in (NEGATIVE_FILMS, NEGATIVE_FILMS[::-1]):
        keep = lambda r, f=fit_film: r.in_catalogue or r.film_id == f
        fitted = pair_gap(pair.a, pair.b,
                          *pair_inputs(rows, group, pair.a, pair.b, keep, value))
        tested = [r for r in rows if r.group == group and r.film_id == test_film]
        through = [r for r in tested
                   if value(pair.a, r.passes[0]) > fitted.t_a
                   and value(pair.b, r.passes[0]) > fitted.t_b]
        recall = evaluate.Proportion(fitted.recalled, fitted.positives)
        lines.append(f"  {group},{name},{fit_film},{_threshold(fitted.t_a)},"
                     f"{_threshold(fitted.t_b)},{f0._proportion(recall)},{test_film},"
                     f"{f0._proportion(evaluate.Proportion(len(through), len(tested)))}")
    return lines


def _threshold(value: float) -> str:
    """A pair threshold; NO_LIMIT (−∞) prints as 'none' (that signal does not cut)."""
    return "none" if value == NO_LIMIT else f0._fmt(value)


def _setters(samples) -> str:
    if not samples:
        return "none"
    return ";".join(f"{s.label}({s.film} {f0._fmt(s.a)}/{f0._fmt(s.b)})" for s in samples)


def pair_line(group: str, p: PairResult) -> str:
    recall = evaluate.Proportion(p.recalled, p.positives)
    return (f"  {group},{p.a}+{p.b},{_threshold(p.t_a)},{_threshold(p.t_b)},"
            f"{'gap' if p.gap else 'none'},{f0._proportion(recall)},"
            f"{_setters(p.setters_a)},{_setters(p.setters_b)}")


# ---------------------------------------------------------------------------
# Neighbour counts
# ---------------------------------------------------------------------------


def neighbour_table(rows: list[FrameRow]) -> list[str]:
    """Median over passes of the per-pass median neighbour counts, per sample kind."""
    lines = [f"neighbours[{len(VIDEO_GROUPS) * 3}]{{group,sample,n,index_frames_median,"
             f"index_frames_max,films_median,films_max}}:"]
    for group in VIDEO_GROUPS:
        in_group = [r for r in rows if r.group == group]
        kinds = {
            f0.OUTCOME_CORRECT: [r.passes[0] for r in in_group
                                 if r.outcome == f0.OUTCOME_CORRECT],
            f0.NOISE_NEGATIVE: [r.passes[0] for r in in_group if not r.in_catalogue],
            f0.NOISE_RUNNER_UP: [r.passes[1] for r in in_group if r.in_catalogue],
        }
        for kind, passes in kinds.items():
            frames_ = [p.nbr_frames_median for p in passes if p.nbr_frames_median is not None]
            films = [p.nbr_films_median for p in passes if p.nbr_films_median is not None]
            lines.append(f"  {group},{kind},{len(frames_)},{_median(frames_)},"
                         f"{_max(frames_)},{_median(films)},{_max(films)}")
    return lines


def _median(values) -> str:
    return f"{statistics.median(values):.1f}" if values else evaluate.NOT_AVAILABLE


def _max(values) -> str:
    return f"{max(values):.1f}" if values else evaluate.NOT_AVAILABLE


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


PASS_FIELDS = ("film", "start_s", "confidence", "hashable", "voting", "distinct_films",
               "distinct_frames", "clusters", "detail", "nbr_frames_median",
               "nbr_films_median")
PASS_PARSE = (str, float, float, int, int, float, float, int, float, float, float)
CSV_COLUMNS = (("path", "film_id", "distortion_type", "in_catalogue", "group", "outcome")
               + tuple(f"{p}_{f}" for p in f0.PASSES for f in PASS_FIELDS))


def to_csv_row(r: FrameRow) -> list[str]:
    cells = [r.path, r.film_id, r.distortion, str(r.in_catalogue).lower(), r.group, r.outcome]
    for p in r.passes:
        cells += [f0._cell(getattr(p, name)) for name in PASS_FIELDS]
    return cells


def from_csv_row(record: dict[str, str]) -> FrameRow:
    passes = []
    for prefix in f0.PASSES:
        values = {name: f0._opt(record[f"{prefix}_{name}"], parse)
                  for name, parse in zip(PASS_FIELDS, PASS_PARSE)}
        passes.append(FramePass(**values))
    return FrameRow(record["path"], record["film_id"], record["distortion_type"],
                    record["in_catalogue"] == "true", record["group"], record["outcome"],
                    tuple(passes))


def write_rows(rows: list[FrameRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(to_csv_row(r) for r in rows)


def read_rows(path: Path) -> list[FrameRow]:
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
            raise ValueError(f"{path} is not an F0b signals CSV (columns differ)")
        return [from_csv_row(record) for record in reader]


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


EMPTY_FRAME_PASS = FramePass(film=None, start_s=None, confidence=0.0)


def as_frame_pass(p) -> FramePass:
    """run_passes returns F0's EMPTY_PASS for a skipped pass; use F0b's empty one."""
    return p if isinstance(p, FramePass) else EMPTY_FRAME_PASS


def measure_clip(conn, row: evaluate.ManifestRow) -> FrameRow | None:
    if not media.has_video(row.path):
        return None
    portrait = evaluate.clip_is_portrait(row.path)
    frames = decode_clip_frames(row.path)
    passes = tuple(as_frame_pass(p) for p in f0.run_passes(
        lambda ex: frame_pass(conn, row.path, frames, ex), row.film_id, row.in_catalogue))
    group = f0.PORTRAIT_GROUP if portrait else f0.LANDSCAPE_GROUP
    return FrameRow(row.path.as_posix(), row.film_id, row.distortion_type, row.in_catalogue,
                    group, f0.outcome(row, passes[0]), passes)


def measure(conn, split: str, manifest: Path) -> list[FrameRow]:
    rows = evaluate.load_manifest(manifest, split)
    out = []
    for number, row in enumerate(rows, start=1):
        print(f"[{number}/{len(rows)}] {row.path.name}", file=sys.stderr)
        measured = measure_clip(conn, row)
        if measured is not None:
            out.append(measured)
    return out


def p0_check(rows: list[FrameRow], f0_rows: list[f0.GroupRow]) -> str:
    """'k/n': video rows whose P0 film and confidence equal the F0 CSV's."""
    by_key = {(r.path, r.group): r for r in f0_rows}
    same = sum(
        (key := (r.path, r.group)) in by_key
        and by_key[key].passes[0].film == r.passes[0].film
        and f0._cell(by_key[key].passes[0].confidence) == f0._cell(r.passes[0].confidence)
        for r in rows)
    return f"{same}/{len(rows)}"


# ---------------------------------------------------------------------------
# Frame dumps
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DumpCase:
    kind: str            # "noise" or "correct"
    row: FrameRow
    pass_no: int         # 0 or 1
    exclude: frozenset[str]


def dump_cases(rows: list[FrameRow], count: int = DUMP_CASES) -> list[DumpCase]:
    portrait = [r for r in rows if r.group == f0.PORTRAIT_GROUP]
    noise = []
    for r in portrait:
        if r.in_catalogue:
            noise.append(DumpCase("noise", r, 1, frozenset({r.film_id})))
        else:
            noise.append(DumpCase("noise", r, 0, NO_EXCLUSION))
    noise.sort(key=lambda c: (-c.row.passes[c.pass_no].confidence, c.row.path))
    correct = sorted((DumpCase("correct", r, 0, NO_EXCLUSION) for r in portrait
                      if r.outcome == f0.OUTCOME_CORRECT),
                     key=lambda c: (c.row.passes[0].confidence, c.row.path))
    return noise[:count] + correct[:count]


def wanted_film_frames(conn, cases: list[DumpCase]):
    """Per case: (winning film, voting frames); and film → needed frame numbers."""
    found, needed = [], {}
    for case in cases:
        lookup = video_lookup(conn, Path(case.row.path), case.exclude)
        film, votes = voting_frames(lookup)
        found.append((film, votes))
        for v in votes:
            needed.setdefault(film, set()).update(f for f, _ in v.matched)
    return found, needed


def iter_film_frames(film_id: str, numbers: set[int]):
    """Yield (number, frame) for the wanted frames of a film, in decode order.

    Decoded sequentially through the ffmpeg pipe (no seeking); stops after the
    last wanted frame. Frames are not kept, so the caller decides what to hold.
    """
    last = max(numbers)
    for number, frame in enumerate(media.video_frames(raw_film_path(film_id))):
        if number in numbers:
            yield number, frame
        if number >= last:
            break


def decode_film_frames(film_id: str, numbers: set[int]) -> dict[int, np.ndarray]:
    """The wanted frames of a film, decoded sequentially (no seeking)."""
    return dict(iter_film_frames(film_id, numbers))


def window_crop(frame: np.ndarray, window_no: int) -> np.ndarray:
    height, width = frame.shape[:2]
    x0, w = window_boxes(width, height)[window_no - 1]
    return frame[:, x0:x0 + w]


def montage(top: list[np.ndarray], bottom: list[np.ndarray]) -> np.ndarray:
    """Query frames side by side over their matched windows (equal heights)."""
    assert top and len(top) == len(bottom), (len(top), len(bottom))
    return np.vstack([np.hstack(top), np.hstack(bottom)])


def _save(path: Path, rgb: np.ndarray) -> None:
    assert cv2.imwrite(str(path), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)), path


def dump_frames(conn, rows: list[FrameRow], out_dir: Path) -> list[str]:
    cases = dump_cases(rows)
    found, needed = wanted_film_frames(conn, cases)
    film_frames = {film: decode_film_frames(film, numbers) for film, numbers in needed.items()}
    lines = [f"frame_dumps[{len(cases)}]{{case,clip,pass,film,confidence,voting}}:"]
    for number, (case, (film, votes)) in enumerate(zip(cases, found), start=1):
        name = f"{number:02d}_{case.kind}_{Path(case.row.path).stem}"
        lines.append(_dump_case(out_dir / name, case, film, votes, film_frames))
    return lines


def _dump_case(folder: Path, case: DumpCase, film, votes, film_frames) -> str:
    folder.mkdir(parents=True, exist_ok=False)
    query = list(media.video_frames(Path(case.row.path)))
    top, bottom = [], []
    for v in votes:
        _save(folder / f"q_{v.frame:03d}.png", query[v.frame])
        film_frame, windows = v.matched[0]
        full = film_frames[film][film_frame]
        crop = window_crop(full, windows[0])
        _save(folder / f"i_{film}_{film_frame:05d}_w{windows[0]:02d}.png", crop)
        _save(folder / f"full_{film}_{film_frame:05d}.png", full)
        top.append(query[v.frame])
        bottom.append(crop)
    p = case.row.passes[case.pass_no]
    if votes:
        _save(folder / "montage.png", montage(top, bottom))
    (folder / "case.txt").write_text(
        f"clip: {case.row.path}\npass: P{case.pass_no}\nfilm: {film}\n"
        f"confidence: {p.confidence}\nvoting_frames: {len(votes)}\n"
        + "".join(f"  q{v.frame} -> {film} frame {v.matched[0][0]} windows "
                  f"{list(v.matched[0][1])} (matched {v.index_frames} index frames, "
                  f"{v.films} films)\n" for v in votes))
    return f"  {folder.name},{Path(case.row.path).name},P{case.pass_no},{film},{p.confidence:.4f},{len(votes)}"


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def report(rows: list[FrameRow], f0_rows: list[f0.GroupRow], signals_csv: Path,
           full: bool, extra: list[str] = ()) -> str:
    lines = [f"f0b_signals: clips={len(rows)} signals_csv={signals_csv.as_posix()}",
             f"p0_matches_f0: {p0_check(rows, f0_rows)}"]
    summaries = [frame_summary(rows, g, s) for g in VIDEO_GROUPS for s in FRAME_SIGNALS]
    summaries += [floor_summary(f0_rows, g, f) for g in f0.GROUPS for f in RATIO_FLOORS[g]]
    lines.append(f"signals[{len(summaries)}]{{group,signal,lowest_correct,negatives_max,"
                 f"runner_ups_max,gap,recall_no_noise}}:")
    lines += [summary_line(s) for s in summaries]
    lines += neighbour_table(rows)
    pair_head = "{group,pair,t_a,t_b,gap,recall_no_noise,set_t_a,set_t_b}:"
    best = {g: best_pair(rows, g) for g in VIDEO_GROUPS}
    lines.append(f"best_pairs[{len(best)}]{pair_head}")
    lines += [pair_line(g, best[g][0]) for g in VIDEO_GROUPS]
    lines.append(f"cross_film[{2 * len(best)}]{{group,pair,fit_on,t_a,t_b,recall,"
                 f"test_film,test_through}}:")
    for g in VIDEO_GROUPS:
        lines += cross_film(rows, g, best[g][0])
    if full:
        every = [(g, p) for g in VIDEO_GROUPS for p in best[g][1]]
        lines.append(f"pairs[{len(every)}]{pair_head}")
        lines += [pair_line(g, p) for g, p in every]
    lines += list(extra)
    lines += ["help[1]:",
              f"  Run `scripts/measure_frame_signals.py --from-csv {signals_csv.as_posix()} "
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
        extra: list[str] = []
        if args.from_csv is not None:
            rows, signals_csv = read_rows(args.from_csv), args.from_csv
        else:
            stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
            signals_csv = evaluate.REPORTS_DIR / f"{stamp}{SIGNALS_SUFFIX}"
            conn = open_video_db(VIDEO_DB_PATH)
            rows = measure(conn, args.split, args.manifest)
            write_rows(rows, signals_csv)
            frames_dir = evaluate.REPORTS_DIR / f"{stamp}{FRAMES_SUFFIX}"
            extra = dump_frames(conn, rows, frames_dir)
            extra.append(f"frames_dir: {frames_dir.as_posix()}")
        print(report(rows, f0_rows, signals_csv, args.full, extra), end="")
    except (OSError, ValueError, KeyError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Run `scripts/measure_frame_signals.py --split dev --f0-csv <f0_csv>`")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
