#!/usr/bin/env python3
"""Task 1a-frames: frame-level look at portrait wrong-film matches (dev, measure only).

Run from the project root (a few minutes: three video passes per clip, then
one sequential decode of each film whose frames were matched):

    caffeinate -i .venv/bin/python scripts/measure_frame_confusion.py \\
        --f0c-csv reports/2026-11-29_1318_f0c_signals.csv \\
        --queries-csv reports/2026-11-29_2234_dev_queries.csv

Clips (dev, portrait):
- the felix <-> cosmos video cases of Task 1a (portrait_wrong_film_report's
  f0c_pair_cases), each with the pass that named the other film;
- the strongest wrong pulls: the top TOP_WRONG passes by wrong-film
  other_films in the F0c CSV (every tie at the last place kept), plus
  EXTRA_CLIPS. A clip missing from the F0c CSV is run live; its P0 is
  checked against the dev queries CSV.

Passes are F0's (measure_fusion_signals.run_passes), voting frames are F0's
(measure_frame_signals.voting_frames), other_films weights are F0c's
(measure_line_signals.other_weights). Per query frame and reported pass the
CSV row holds: voted, detail (std of the 32x32 luma grid), brightness (its
mean), the flatness check, the best match in the named film (lowest Hamming,
on-line matches first for a voting frame), the brightness of that matched
film window, its other-film matches and its contribution to other_films.

Film frames are decoded sequentially through the same ffmpeg pipe as the
index (media.video_frames; no seeking). Every extracted matched window is
re-hashed and compared with the stored index hash (extraction_check).

Nothing in sceneit/ or the index is changed. Inputs named *test* are refused.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_frame_signals as fb  # noqa: E402  (sibling scripts)
import measure_fusion_signals as f0  # noqa: E402
import measure_line_signals as f0c  # noqa: E402
import portrait_wrong_film_report as pw  # noqa: E402

from sceneit import evaluate, media  # noqa: E402
from sceneit.video_fingerprint import (frame_hashes, hamming, is_flat,  # noqa: E402
                                       luma, to_hash_grid)
from sceneit.video_index import (HAMMING_MAX, VIDEO_DB_PATH, match_order,  # noqa: E402
                                 open_video_db, result_from_lookup, to_unsigned,
                                 video_lookup)

# Strongest wrong pulls taken from the F0c CSV. Set by the task.
TOP_WRONG = 6

# Clips added by the user to the strongest wrong pulls (Task 1a-frames plan).
EXTRA_CLIPS = ("felix_busts_a_bubble_309.6s_crop916o_x416",
               "mclintock_4623.1s_crop916o_x17")

# felix <-> cosmos montages: this many per direction, at most one per segment.
PAIR_MONTAGES_PER_DIRECTION = 2

# Montage frames per case, and their enlargement (display only; every hash
# and measure comes from the native frame). Set by the task.
MONTAGE_FRAMES = 8
MONTAGE_SCALE = 4
LABEL_HEIGHT_PX = 14
LABEL_FONT_SCALE = 0.35

# "Edge" votes: the two outermost Hamming distances a match may have. A DCT
# hash thresholded at the median of 64 coefficients has 32 one-bits, so two
# hashes differ by an even count and the accepted distances are 0, 2, ..., 10.
# A description of the accepted range, not a tuned value.
EDGE_HAMMING = HAMMING_MAX - 2

# Two CSV floats written with 6 decimals are "the same" within this.
CSV_TOLERANCE = 1e-6

ROLE_WRONG = "wrong"
ROLE_RIGHT = "right"
SUFFIX = "_frame_confusion"


# ---------------------------------------------------------------------------
# Clip selection (pure)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Pull:
    """One wrong-film pass picked for study."""

    clip: str          # file stem
    pass_no: int
    film: str
    other_films: float
    source: str        # "pair" (felix<->cosmos), "top", "extra"


def wrong_passes(f0c_rows) -> list[Pull]:
    """Every portrait pass in the F0c rows naming a film other than the clip's own."""
    out = []
    for r in f0c_rows:
        if r.group != f0.PORTRAIT_GROUP:
            continue
        for number, p in enumerate(r.passes):
            if p.film and p.film != r.film_id and p.other_films is not None:
                out.append(Pull(Path(r.path).stem, number, p.film, p.other_films, "top"))
    return out


def top_with_ties(pulls: list[Pull], k: int) -> list[Pull]:
    """The k largest by other_films (ties by clip name), plus every tie at place k."""
    ordered = sorted(pulls, key=lambda p: (-p.other_films, p.clip, p.pass_no))
    if len(ordered) <= k:
        return ordered
    last = ordered[k - 1].other_films
    return [p for p in ordered if p.other_films >= last]


def strongest_extra(pulls: list[Pull], clip: str) -> Pull | None:
    """The clip's wrong pass with the largest other_films, None if it has none."""
    mine = [p for p in pulls if p.clip == clip]
    if not mine:
        return None
    best = top_with_ties(mine, 1)[0]
    return Pull(best.clip, best.pass_no, best.film, best.other_films, "extra")


def pair_pulls(f0c_rows) -> list[Pull]:
    """Task 1a's felix<->cosmos portrait video cases."""
    return [Pull(Path(r.path).stem, pw.PASS_NAMES.index(name), p.film, p.other_films, "pair")
            for r, name, p in pw.f0c_pair_cases(f0c_rows) if r.group == f0.PORTRAIT_GROUP]


def pair_montages(pulls: list[Pull], segment_of, per_direction: int) -> list[Pull]:
    """Top per_direction pulls per named film by other_films, one per segment."""
    out = []
    for film in sorted({p.film for p in pulls}):
        seen, kept = set(), []
        for p in sorted((p for p in pulls if p.film == film),
                        key=lambda p: (-p.other_films, p.clip)):
            if segment_of(p.clip) in seen:
                continue
            seen.add(segment_of(p.clip))
            kept.append(p)
            if len(kept) == per_direction:
                break
        out += kept
    return out


# ---------------------------------------------------------------------------
# Per-frame measures (pure)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrameLook:
    """detail, brightness and flatness of one frame's 32x32 luma grid."""

    detail: float
    brightness: float
    flat: bool


def frame_look(frame_rgb: np.ndarray) -> FrameLook:
    grid = to_hash_grid(luma(frame_rgb))
    return FrameLook(float(np.std(grid)), float(np.mean(grid)), is_flat(grid))


@dataclass(frozen=True)
class Candidate:
    """One match of the named film for one query frame."""

    film_frame: int
    window: int
    hamming: int
    on_line: bool


def best_candidate(candidates: list[Candidate], voted: bool) -> Candidate | None:
    """Lowest Hamming (on-line matches only when the frame voted); ties to the lower frame."""
    pool = [c for c in candidates if c.on_line] if voted else candidates
    if not pool:
        return None
    return min(pool, key=lambda c: match_order(c.hamming, c.film_frame, c.window))


def contributions(other_counts: dict[int, int], voting: set[int], hashable: int) -> dict[int, float]:
    """Per query frame: its share of other_films (0 for a non-voting frame)."""
    frames = sorted(voting)
    weights = f0c.other_weights([other_counts.get(f, 0) for f in frames])
    out = {f: 0.0 for f in other_counts}
    for frame, weight in zip(frames, weights):
        out[frame] = weight / hashable if hashable else 0.0
    return out


def low_detail_share(detail: dict[int, float], contribution: dict[int, float],
                     cut: float) -> float:
    """Share of the summed contribution from frames with detail strictly below cut."""
    total = sum(contribution.values())
    if total == 0:
        return 0.0
    return sum(c for f, c in contribution.items() if detail[f] < cut) / total


def weighted_mean(values: dict[int, float], weights: dict[int, float]) -> float | None:
    total = sum(weights.get(f, 0.0) for f in values)
    if total == 0:
        return None
    return sum(v * weights.get(f, 0.0) for f, v in values.items()) / total


@dataclass(frozen=True)
class Landing:
    """Where a pass's votes land in the named film."""

    voting: int
    distinct_film_frames: int
    top_frame_share: float
    film_frame_clusters: int


def landing(best_frames: list[int], best_hashes: list[int],
            max_distance: int = HAMMING_MAX) -> Landing:
    """From the best on-line film frame (and its stored hash) of each voting frame."""
    assert len(best_frames) == len(best_hashes)
    if not best_frames:
        return Landing(0, 0, 0.0, 0)
    counts = {f: best_frames.count(f) for f in set(best_frames)}
    return Landing(len(best_frames), len(counts), max(counts.values()) / len(best_frames),
                   len(set(fb.cluster_labels(best_hashes, max_distance))))


def montage_frames(contribution: dict[int, float], count: int = MONTAGE_FRAMES) -> list[int]:
    """Top count voting frames by contribution; ties to the lower frame number."""
    voting = [f for f, c in contribution.items() if c > 0]
    return sorted(voting, key=lambda f: (-contribution[f], f))[:count]


def extraction_hamming(film_frame_rgb: np.ndarray, window: int, stored: int) -> int:
    """Hamming distance from a re-hashed film window to its stored index hash."""
    hashes = dict(frame_hashes(film_frame_rgb, with_windows=True))
    assert window in hashes, f"window {window} is flat in the extracted frame"
    return hamming(hashes[window], stored)


def window_brightness(film_frame_rgb: np.ndarray, window: int) -> float:
    return frame_look(fb.window_crop(film_frame_rgb, window)).brightness


# ---------------------------------------------------------------------------
# Passes (live)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PassLook:
    """One video pass and the lookup it came from (film None without a line)."""

    film: str | None
    start_s: float | None
    confidence: float
    other_films: float | None
    lookup: object = None
    line_valid: bool | None = None   # None without a film


def run_pass(conn, clip: Path, frames: fb.ClipFrames, exclude: frozenset[str]) -> PassLook:
    lookup = video_lookup(conn, clip, exclude)
    assert lookup.hashable == len(frames.hash_of), (clip, lookup.hashable)
    result = result_from_lookup(conn, lookup)
    if result is None or result.film_id is None:
        return PassLook(None, None, 0.0, None, lookup)
    return PassLook(result.film_id, result.start_s, result.confidence, result.other_films,
                    lookup, result.line_valid)


@dataclass(frozen=True)
class ClipRun:
    row: evaluate.ManifestRow
    frames: fb.ClipFrames
    looks: list[FrameLook]
    passes: tuple  # P0, P1, P2 (f0.EMPTY_PASS when run_passes skipped one)


def run_clip(conn, row: evaluate.ManifestRow) -> ClipRun:
    frames = fb.decode_clip_frames(row.path)
    looks = [frame_look(f) for f in frames.frames]
    passes = f0.run_passes(lambda ex: run_pass(conn, row.path, frames, ex),
                           row.film_id, row.in_catalogue)
    return ClipRun(row, frames, looks, passes)


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= CSV_TOLERANCE


def same_pass(live, film: str | None, confidence: float, other_films: float | None) -> bool:
    return (live.film == film and _close(live.confidence, confidence)
            and _close(getattr(live, "other_films", None), other_films))


def f0c_pass_checks(stem: str, run: ClipRun, f0c_row, passes=(0, 1, 2)) -> list[tuple]:
    """(clip, pass, ok) for each of the given passes that names a film in the F0c row."""
    return [(stem, number, same_pass(run.passes[number], p.film, p.confidence, p.other_films))
            for number, p in enumerate(f0c_row.passes) if number in passes and p.film]


def queries_p0_check(stem: str, run: ClipRun, q: dict[str, str]) -> tuple:
    """(clip, 0, ok): the live P0 against the clip's row in a dev queries CSV."""
    return (stem, 0, same_pass(run.passes[0], q["video_film"] or None,
                               float(q["video_confidence"] or 0.0),
                               float(q["video_other_films"]) if q["video_other_films"] else None))


def identity_checks(runs: dict[str, ClipRun], f0c_by_stem, queries_by_stem) -> list[tuple]:
    """(clip, pass, ok) for every pass present in a CSV (a film named there)."""
    out = []
    for stem, run in sorted(runs.items()):
        if stem in f0c_by_stem:
            out += f0c_pass_checks(stem, run, f0c_by_stem[stem])
        else:
            out.append(queries_p0_check(stem, run, queries_by_stem[stem]))
    return out


# ---------------------------------------------------------------------------
# Per-frame rows of one pass
# ---------------------------------------------------------------------------


def named_film_matches(lookup) -> tuple[str, dict[int, list[tuple[int, tuple[int, ...], bool]]],
                                        dict[int, int], dict[int, int]]:
    """(film, query frame -> [(film frame, windows, on_line)], other-film index
    frames per query frame, distinct other films per query frame)."""
    m = lookup.matches
    chosen = set(f0.voting_matches(lookup))
    winner = int(m.film_index[min(chosen)])
    by_frame: dict[int, list] = {}
    other: dict[int, int] = {}
    other_films: dict[int, set] = {}
    for i in range(len(m)):
        q = int(m.voter_id[i])
        if int(m.film_index[i]) == winner:
            frame = int(round(m.film_time_s[i] * media.VIDEO_FPS))
            by_frame.setdefault(q, []).append((frame, lookup.windows[i], i in chosen))
        else:
            other[q] = other.get(q, 0) + 1
            other_films.setdefault(q, set()).add(int(m.film_index[i]))
    return (m.film_ids[winner], by_frame, other,
            {q: len(films) for q, films in other_films.items()})


@dataclass
class PassFrames:
    """Per-frame data of one reported pass."""

    stem: str
    pass_no: int
    role: str
    film: str
    other_films: float
    hashable: int
    voting: set[int]
    best: dict[int, Candidate]
    other: dict[int, int]
    other_film_count: dict[int, int]
    contribution: dict[int, float]


def pass_frames(run: ClipRun, pass_no: int, stored) -> PassFrames:
    """stored(film, frame, window) -> unsigned stored hash."""
    p = run.passes[pass_no]
    film, by_frame, other, other_count = named_film_matches(p.lookup)
    assert film == p.film, (film, p.film)
    voting = {q for q, ms in by_frame.items() if any(on for _, _, on in ms)}
    best = {}
    for q, ms in by_frame.items():
        candidates = [Candidate(f, w, hamming(run.frames.hash_of[q], stored(film, f, w)), on)
                      for f, windows, on in ms for w in windows]
        found = best_candidate(candidates, q in voting)
        if found is not None:
            best[q] = found
    hashable = p.lookup.hashable
    every = {q: other.get(q, 0) for q in run.frames.hash_of}
    contribution = contributions(every, voting, hashable)
    assert abs(sum(contribution.values()) - p.other_films) < 1e-9, (run.row.path, pass_no)
    role = ROLE_RIGHT if (run.row.in_catalogue and film == run.row.film_id) else ROLE_WRONG
    return PassFrames(run.row.path.stem, pass_no, role, film, p.other_films, hashable,
                      voting, best, other, other_count, contribution)


def needed_matches(run: ClipRun, pass_no: int) -> tuple[str, set[int]]:
    film, by_frame, _, _ = named_film_matches(run.passes[pass_no].lookup)
    return film, {f for ms in by_frame.values() for f, _, _ in ms}


# ---------------------------------------------------------------------------
# Index and film access (read-only)
# ---------------------------------------------------------------------------


def stored_hashes(conn, film: str, frames: set[int]) -> dict[tuple[int, int], int]:
    """(frame_no, window_no) -> unsigned hash for the wanted frames of one film (one scan)."""
    out = {}
    for frame_no, window_no, value in conn.execute(
            "SELECT frame_no, window_no, hash FROM hashes WHERE film_id = ?", (film,)):
        if frame_no in frames:
            out[(frame_no, window_no)] = to_unsigned(value)
    return out


@dataclass(frozen=True)
class FilmWindow:
    brightness: float
    extraction_hamming: int


def film_windows(film: str, wanted: dict[int, set[int]], stored: dict, keep: set[int]):
    """Decode a film sequentially once; per (frame, window) its brightness and
    extraction check. Returns (stats, full frames kept for montages)."""
    stats, kept, seen = {}, {}, set()
    for frame, picture in fb.iter_film_frames(film, set(wanted)):
        seen.add(frame)
        for w in wanted[frame]:
            stats[(frame, w)] = FilmWindow(window_brightness(picture, w),
                                           extraction_hamming(picture, w, stored[(frame, w)]))
        if frame in keep:
            kept[frame] = picture
    assert seen == set(wanted), f"{film}: frames missing from the decode"
    return stats, kept


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


CSV_COLUMNS = ("clip", "pass", "role", "named_film", "query_frame", "hashable", "flat",
               "detail", "brightness", "voted", "best_film_frame", "best_film_time_s",
               "best_window", "best_hamming", "film_brightness", "extraction_hamming",
               "other_index_frames", "other_films_matched", "contribution",
               "contribution_share")


def _num(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float):
        return f"{value:.6f}"
    return str(value)


def csv_rows(run: ClipRun, pf: PassFrames, windows) -> list[list[str]]:
    rows = []
    for q, look in enumerate(run.looks):
        b = pf.best.get(q)
        fw = windows[pf.film].get((b.film_frame, b.window)) if b else None
        c = pf.contribution.get(q, 0.0)
        rows.append([pf.stem, f"P{pf.pass_no}", pf.role, pf.film, q, q in run.frames.hash_of,
                     look.flat, look.detail, look.brightness, q in pf.voting,
                     b.film_frame if b else None,
                     b.film_frame / media.VIDEO_FPS if b else None,
                     b.window if b else None, b.hamming if b else None,
                     fw.brightness if fw else None, fw.extraction_hamming if fw else None,
                     pf.other.get(q, 0), pf.other_film_count.get(q, 0), c,
                     c / pf.other_films if pf.other_films else 0.0])
    return [[_num(v) for v in r] for r in rows]


def write_csv(rows: list[list[str]], path: Path) -> None:
    with path.open("x", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PassSummary:
    pf: PassFrames
    median_detail: float
    low_detail_share: float
    mean_detail: float | None
    mean_brightness: float | None
    mean_brightness_gap: float | None
    land: Landing


def summarise(run: ClipRun, pf: PassFrames, windows, stored) -> PassSummary:
    hashable = sorted(run.frames.hash_of)
    detail = {q: run.looks[q].detail for q in hashable}
    cut = statistics.median(detail.values())
    voting = sorted(pf.voting)
    weights = {q: pf.contribution[q] for q in voting}
    film_bright = {q: windows[pf.film][(pf.best[q].film_frame, pf.best[q].window)].brightness
                   for q in voting}
    gap = {q: abs(run.looks[q].brightness - film_bright[q]) for q in voting}
    land = landing([pf.best[q].film_frame for q in voting],
                   [stored(pf.film, pf.best[q].film_frame, pf.best[q].window) for q in voting])
    return PassSummary(
        pf, cut, low_detail_share(detail, pf.contribution, cut),
        weighted_mean({q: detail[q] for q in voting}, weights),
        weighted_mean({q: run.looks[q].brightness for q in voting}, weights),
        weighted_mean(gap, weights), land)


def summary_row(s: PassSummary) -> str:
    v = s.pf
    return (f"  {v.stem},P{v.pass_no},{v.role},{v.film},{_num(v.other_films)},"
            f"{s.land.voting}/{v.hashable},{_num(s.median_detail)},{_num(s.low_detail_share)},"
            f"{_num(s.mean_detail)},{_num(s.mean_brightness)},{_num(s.mean_brightness_gap)},"
            f"{s.land.distinct_film_frames},{_num(s.land.top_frame_share)},"
            f"{s.land.film_frame_clusters}")


SUMMARY_HEAD = ("{clip,pass,role,film,other_films,voting/hashable,clip_median_detail,"
                "low_detail_share,wmean_detail,wmean_brightness,wmean_brightness_gap,"
                "distinct_film_frames,top_frame_share,film_frame_clusters}:")


# ---------------------------------------------------------------------------
# Montages
# ---------------------------------------------------------------------------


def enlarge(rgb: np.ndarray, scale: int = MONTAGE_SCALE) -> np.ndarray:
    """Nearest-neighbour enlargement for viewing only."""
    return cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)


def label_strip(text: str, width: int) -> np.ndarray:
    strip = np.full((LABEL_HEIGHT_PX, width, 3), 255, np.uint8)
    cv2.putText(strip, text, (2, LABEL_HEIGHT_PX - 4), cv2.FONT_HERSHEY_SIMPLEX,
                LABEL_FONT_SCALE, (0, 0, 0), 1, cv2.LINE_AA)
    return strip


def save_montage(folder: Path, run: ClipRun, pf: PassFrames, film_frames) -> list[tuple]:
    """Query frame over matched film window for the top voting frames.
    Returns (query frame, film frame, window, hamming) per column."""
    folder.mkdir(parents=True, exist_ok=False)
    top, bottom, labels, cols = [], [], [], []
    for q in montage_frames(pf.contribution):
        b = pf.best[q]
        full = film_frames[pf.film][b.film_frame]
        crop = fb.window_crop(full, b.window)
        query = run.frames.frames[q]
        assert query.shape == crop.shape, (query.shape, crop.shape)
        fb._save(folder / f"q_{q:03d}.png", query)
        fb._save(folder / f"i_{pf.film}_{b.film_frame:05d}_w{b.window:02d}.png", crop)
        fb._save(folder / f"full_{pf.film}_{b.film_frame:05d}.png", full)
        top.append(enlarge(query))
        bottom.append(enlarge(crop))
        labels.append(label_strip(f"{b.film_frame / media.VIDEO_FPS:.1f}s h{b.hamming}",
                                  top[-1].shape[1]))
        cols.append((q, b.film_frame, b.window, b.hamming))
    if cols:
        picture = np.vstack([fb.montage(top, bottom), np.hstack(labels)])
        fb._save(folder / "montage.png", picture)
    return cols


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def table(name: str, head: str, rows: list[str]) -> list[str]:
    return [f"{name}[{len(rows)}]{head}"] + rows


def report_head(f0c_csv: Path, queries_csv: Path, runs, checks, shapes, seconds) -> list[str]:
    ok = sum(1 for *_, good in checks if good)
    lines = [f"frame_confusion: split=dev clips={len(runs)} f0c_csv={f0c_csv.as_posix()} "
             f"queries_csv={queries_csv.as_posix()}",
             f"identity_expected: {len(checks)} (passes with a film named in the CSVs)",
             f"identity: {ok}/{len(checks)}"]
    lines += [f"identity_mismatch: {stem} P{n}" for stem, n, good in checks if not good]
    lines += [f"frame_shapes: query={shapes[0]} film_window={shapes[1]} "
              f"montage_scale=x{MONTAGE_SCALE}",
              "low_detail_cut: detail below the median detail of the clip's own hashable frames",
              f"run_seconds: {seconds:.0f}"]
    return lines


def edge_counts(hammings: list[list[int]], edge: int) -> tuple[int, int, int, int]:
    """(voting frames at Hamming >= edge, voting frames, passes whose every vote
    is >= edge, passes with votes) from each pass's best-match distances."""
    passes = [h for h in hammings if h]
    frames = [d for h in passes for d in h]
    return (sum(d >= edge for d in frames), len(frames),
            sum(min(h) >= edge for h in passes), len(passes))


def role_lines(frames_of: dict, runs, windows) -> list[str]:
    """Wrong vs right passes: how close their votes are and the brightness gap."""
    rows = []
    for role in (ROLE_WRONG, ROLE_RIGHT):
        mine = [(key, pf) for key, pf in sorted(frames_of.items()) if pf.role == role]
        hammings = [[pf.best[q].hamming for q in sorted(pf.voting)] for _, pf in mine]
        at_edge, frames, all_edge, passes = edge_counts(hammings, EDGE_HAMMING)
        gaps = [abs(runs[key[0]].looks[q].brightness
                    - windows[pf.film][(pf.best[q].film_frame, pf.best[q].window)].brightness)
                for key, pf in mine for q in pf.voting]
        rows.append(
            f"  {role},{passes},"
            f"{evaluate.format_proportion(evaluate.Proportion(all_edge, passes))},{frames},"
            f"{evaluate.format_proportion(evaluate.Proportion(at_edge, frames))},"
            f"{_num(statistics.median(gaps)) if gaps else 'n/a'},"
            f"{_num(max(gaps)) if gaps else 'n/a'}")
    return table("by_role", "{role,passes,passes_no_vote_below_edge,voting_frames,"
                 "frames_at_edge,median_brightness_gap,max_brightness_gap}:", rows) + [
        f"edge_hamming: {EDGE_HAMMING} (HAMMING_MAX {HAMMING_MAX} minus one even step; "
        "frames of one pass are not independent, so the frame interval is optimistic)"]


def clip_list(pulls: list[Pull], montaged: set[tuple[str, int]]) -> list[str]:
    rows = [f"  {p.source},{p.clip},P{p.pass_no},{p.film},{_num(p.other_films)},"
            f"{str((p.clip, p.pass_no) in montaged).lower()}"
            for p in pulls]
    return table("cases", "{source,clip,pass,named,other_films,montage}:", rows)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def choose_pulls(f0c_rows, dev_rows) -> tuple[list[Pull], list[Pull]]:
    """(all pulls studied, pulls that get a montage)."""
    wrong = wrong_passes(f0c_rows)
    top = top_with_ties(wrong, TOP_WRONG)
    extras = []
    for clip in EXTRA_CLIPS:
        found = strongest_extra(wrong, clip)
        extras.append(found if found else Pull(clip, 0, "", 0.0, "extra"))
    pairs = pair_pulls(f0c_rows)
    segment = {r.path.stem: (r.film_id, r.true_start_s) for r in dev_rows}
    montaged = top + extras + pair_montages(pairs, segment.__getitem__,
                                            PAIR_MONTAGES_PER_DIRECTION)
    return pairs + top + extras, montaged


def resolve_live_pulls(pulls: list[Pull], runs) -> list[Pull]:
    """Fill a live-run extra (no F0c row) with its P0 film and other_films."""
    out = []
    for p in pulls:
        if p.film:
            out.append(p)
            continue
        live = runs[p.clip].passes[0]
        out.append(Pull(p.clip, 0, live.film, live.other_films, p.source))
    return out


def measure(args) -> tuple[str, str]:
    started = time.monotonic()
    f0c_rows = f0c.read_rows(args.f0c_csv)
    dev_rows = evaluate.load_manifest(args.manifest, "dev")
    by_stem = {r.path.stem: r for r in dev_rows}
    pulls, montaged = choose_pulls(f0c_rows, dev_rows)
    stems = sorted({p.clip for p in pulls})
    assert all(s in by_stem for s in stems), "every clip must be split == dev"
    conn = open_video_db(VIDEO_DB_PATH)
    runs = {}
    for number, stem in enumerate(stems, start=1):
        print(f"[{number}/{len(stems)}] {stem}", file=sys.stderr)
        assert evaluate.clip_is_portrait(by_stem[stem].path), stem
        runs[stem] = run_clip(conn, by_stem[stem])
    pulls = resolve_live_pulls(pulls, runs)
    montaged = resolve_live_pulls(montaged, runs)
    with args.queries_csv.open(newline="") as fh:
        queries = {Path(r["path"]).stem: r for r in csv.DictReader(fh)}
    f0c_by_stem = {Path(r.path).stem: r for r in f0c_rows if r.group == f0.PORTRAIT_GROUP}
    checks = identity_checks(runs, f0c_by_stem, queries)
    for p in pulls:
        assert runs[p.clip].passes[p.pass_no].film == p.film, (p, "live pass names another film")
    return finish(args, conn, runs, pulls, montaged, checks, started)


def reported_passes(pulls: list[Pull], runs) -> list[tuple[str, int]]:
    """(clip, pass) to dump: each wrong pass, plus P0 when it names the right film."""
    wanted = {(p.clip, p.pass_no) for p in pulls}
    for stem, run in runs.items():
        if run.passes[0].film is not None:
            wanted.add((stem, 0))
    return sorted(wanted)


def finish(args, conn, runs, pulls, montaged, checks, started) -> tuple[str, str]:
    reported = reported_passes(pulls, runs)
    needs: dict[str, set[int]] = {}
    for stem, n in reported:
        film, frames = needed_matches(runs[stem], n)
        needs.setdefault(film, set()).update(frames)
    stored_by_film = {film: stored_hashes(conn, film, frames) for film, frames in needs.items()}

    def stored(film, frame, window):
        return stored_by_film[film][(frame, window)]

    frames_of = {(s, n): pass_frames(runs[s], n, stored) for s, n in reported}
    montage_keys = {(p.clip, p.pass_no) for p in montaged}
    windows, film_frames, checked = {}, {}, []
    best_wanted: dict[str, dict[int, set[int]]] = {}
    keep: dict[str, set[int]] = {}
    for key, pf in frames_of.items():
        for q, b in pf.best.items():
            best_wanted.setdefault(pf.film, {}).setdefault(b.film_frame, set()).add(b.window)
        if key in montage_keys:
            keep.setdefault(pf.film, set()).update(
                pf.best[q].film_frame for q in montage_frames(pf.contribution))
    for film in sorted(best_wanted):
        print(f"decoding {film}", file=sys.stderr)
        windows[film], film_frames[film] = film_windows(
            film, best_wanted[film], stored_by_film[film], keep.get(film, set()))
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    out_dir = evaluate.REPORTS_DIR / f"{stamp}{SUFFIX}"
    csv_path = evaluate.REPORTS_DIR / f"{stamp}{SUFFIX}.csv"
    rows = [r for key in reported for r in csv_rows(runs[key[0]], frames_of[key], windows)]
    write_csv(rows, csv_path)
    summaries = {key: summarise(runs[key[0]], pf, windows, stored)
                 for key, pf in frames_of.items()}
    montage_lines = []
    for number, p in enumerate(montaged, start=1):
        pf = frames_of[(p.clip, p.pass_no)]
        folder = out_dir / f"{number:02d}_{p.clip}_P{p.pass_no}"
        for q, frame, w, h in save_montage(folder, runs[p.clip], pf, film_frames):
            montage_lines.append(f"  {folder.name},{q},{pf.film},{frame},{w},{h},"
                                 f"{windows[pf.film][(frame, w)].extraction_hamming}")
    shapes = first_shapes(runs, film_frames, frames_of)
    lines = report_head(args.f0c_csv, args.queries_csv, runs, checks, shapes,
                        time.monotonic() - started)
    lines += clip_list(pulls, montage_keys)
    lines += summary_lines(pulls, summaries)
    lines += role_lines(frames_of, runs, windows)
    every = [fw.extraction_hamming for film in windows for fw in windows[film].values()]
    lines.append(f"extraction_check: max_hamming={max(every)} n={len(every)} "
                 f"nonzero={sum(1 for h in every if h)}")
    lines += table("montage_frames",
                   "{case,query_frame,film,film_frame,window,query_hamming,extraction_hamming}:",
                   montage_lines)
    lines += [f"csv: {csv_path.as_posix()}", f"montage_dir: {out_dir.as_posix()}",
              "help[1]:",
              "  Run `scripts/measure_frame_confusion.py --f0c-csv <f0c_csv> "
              "--queries-csv <dev_queries_csv>`"]
    return "\n".join(lines) + "\n", stamp


def first_shapes(runs, film_frames, frames_of) -> tuple[str, str]:
    query = {str(r.frames.frames[0].shape) for r in runs.values()}
    window = set()
    for pf in frames_of.values():
        for b in pf.best.values():
            if b.film_frame in film_frames.get(pf.film, {}):
                window.add(str(fb.window_crop(film_frames[pf.film][b.film_frame],
                                              b.window).shape))
    return "|".join(sorted(query)), "|".join(sorted(window))


def summary_lines(pulls: list[Pull], summaries) -> list[str]:
    """Each wrong pass, with the same clip's right-film P0 on the next row."""
    rows = []
    for p in sorted(pulls, key=lambda p: (p.source, -p.other_films, p.clip)):
        rows.append(summary_row(summaries[(p.clip, p.pass_no)]))
        right = summaries.get((p.clip, 0))
        if right is not None and right.pf.role == ROLE_RIGHT:
            rows.append(summary_row(right))
        else:
            rows.append(f"  {p.clip},P0,right,n/a,,,,,,,,,,")
    return table("summary", SUMMARY_HEAD, rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--f0c-csv", type=Path, required=True)
    parser.add_argument("--queries-csv", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=evaluate.MANIFEST_PATH)
    args = parser.parse_args(argv)
    fix = ("Run `scripts/measure_frame_confusion.py --f0c-csv <f0c_csv> "
           "--queries-csv <dev_queries_csv>`")
    for path in (args.f0c_csv, args.queries_csv):
        if pw.refused(path):
            return pw.error(f"{path} looks like a test-split file; the test split is spent", fix)
    try:
        text, stamp = measure(args)
    except (OSError, ValueError, KeyError) as error:
        return pw.error(str(error), fix)
    out = evaluate.REPORTS_DIR / f"{stamp}{SUFFIX}.txt"
    out.write_text(text)
    print(text, end="")
    print(f"report: {out.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
