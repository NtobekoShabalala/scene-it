#!/usr/bin/env python3
"""Task MS-1: pooled evidence over several scenes (measure only).

Run from the project root, once per clip set:

    caffeinate -i .venv/bin/python scripts/measure_multiscene.py --clips multiscene
    caffeinate -i .venv/bin/python scripts/measure_multiscene.py --clips dev

Then `scripts/multiscene_report.py` builds every table from the CSVs.

The matcher finds one line, film_time = start + speed × clip_time. A clip of
several scenes has one line per scene. So, per path (peel):
1. take the best line over all films (voting.best_line, unchanged);
2. the frames (picture) or hashes (sound) with a match within
   REFIT_RESIDUAL_S of it voted for it: record its evidence, remove them;
3. repeat on what is left.
Each frame or hash is removed with the line it voted for, so it counts once.

Evidence of a line, per voter: picture 1 (landscape) and 1 / (1 + matches in
other films) (portrait, as video_index.other_film_matches); sound, hashes
within 8 ms of the line (as experiment 4c). Sound is pooled for step A and for
each speed-corrected pass today's query would try.

Two modes: "present" as the app runs, and "hidden" with the clip's own films
treated as not indexed, so the best wrong film shows (how thresholds were set).

Nothing in sceneit/ changes. Only dev clips are read: the test split and the
real-world set are refused.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple, dataclass, fields, replace
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_frame_signals as fb  # noqa: E402  (sibling scripts)
import multiscene_manifest as mm  # noqa: E402

from sceneit import audio_query as aq  # noqa: E402
from sceneit import evaluate, index, media, query  # noqa: E402
from sceneit.fingerprint import ClipAudio, clip_hashes, decode_clip_audio  # noqa: E402
from sceneit.film_durations import all_film_seconds  # noqa: E402
from sceneit.ingest import CLIP_DURATION_SECONDS  # noqa: E402
from sceneit.manifest import MANIFEST_PATH, load_manifest  # noqa: E402
from sceneit.speed_search import (TAPE_STEP_PCT, resample_hashes,  # noqa: E402
                                  resample_ratio, search_peaks)
from sceneit.video_index import (VIDEO_DB_PATH, VideoLookup, cluster_count,  # noqa: E402
                                 match_order, open_video_db, video_lookup)
from sceneit.voting import (MIN_FIT_TIMES, REFIT_RESIDUAL_S, LineVote, Matches,  # noqa: E402
                            best_line, line_inside_film, near_line_mask)

MULTISCENE, DEV = "multiscene", "dev"
PRESENT, HIDDEN = "present", "hidden"
PICTURE, SOUND = "picture", "sound"

# Lines taken per pass, above the most scenes in the set (6). Caps, not tuned.
# The picture loop nearly always ends by itself. Sound always has some chance
# line left, and each line costs a full vote, so its cap is what ends it.
MAX_LINES = {PICTURE: 12, SOUND: 8}
# Where in the clip a line's evidence sits: the middle 90% of its voters' times,
# so that one stray chance hash cannot stretch it.
CORE_PERCENTILES = (5, 95)
WORKERS = 3   # processes: 8 GB machine
PROGRESS_GROUPS = 10   # a progress line on stderr every this many groups

LINES_SUFFIX, FILMS_SUFFIX, CLIPS_SUFFIX = "_lines.csv", "_films.csv", "_clips.csv"
REPORTS_DIR = Path("reports")


@dataclass(frozen=True)
class LineRow:
    """One line of one pass. evidence_other is the portrait weight, support the
    voter count, tight the hashes within 8 ms (sound only)."""

    path: str
    channel: str        # PICTURE or SOUND
    mode: str           # PRESENT or HIDDEN
    pass_no: int        # sound: 0 = step A, then the speed-corrected passes
    round_no: int       # 1 = the matcher's own best line
    film: str
    start_s: float      # film time at clip time 0
    speed: float
    fit: str
    votes: int          # the matcher's bin-pair votes
    support: int
    times: int          # different clip times among the voters
    evidence_other: float
    tight: int
    total: int          # hashable frames, or the pass's hashes
    first_s: float      # clip time of the first and last voter
    last_s: float
    core_from_s: float  # CORE_PERCENTILES of the evidence's clip times (sound:
    core_to_s: float    # the hashes within 8 ms, when there are any)
    film_s: float
    clip_s: float
    valid_whole: bool   # today's rule: the whole clip on this line
    valid_own: bool     # only the voted span
    valid_stretched: bool  # the span up to the neighbouring lines' votes


@dataclass(frozen=True)
class FilmRow:
    """Distinct images behind one film's pooled frames (picture only)."""

    path: str
    mode: str
    film: str
    frames: int
    film_images: int    # clusters of the stored hashes landed on (today's rule)
    clip_images: int    # clusters of the clip's own frames


@dataclass(frozen=True)
class ClipRow:
    """One clip: today's answer (query_clip) and what was there to query."""

    path: str
    clip_s: float
    portrait: bool
    frames: int
    hashes: int
    film: str
    start_s: float | None
    branch: str
    picture_film: str
    picture_start_s: float | None
    picture_score: float | None
    sound_film: str
    sound_start_s: float | None
    sound_score: float | None
    baseline_ms: float | None
    pooled_ms: float    # rough: processes share the machine, repeated sounds are reused


@dataclass(frozen=True)
class Peeled:
    """One line and the rows of the full Matches that voted for it."""

    line: LineVote
    rows: np.ndarray
    voters: np.ndarray


# ---------------------------------------------------------------------------
# Peeling (pure)
# ---------------------------------------------------------------------------


def take(matches: Matches, keep: np.ndarray) -> Matches:
    """The rows of matches where keep is True (or at those row numbers)."""
    return Matches(matches.film_ids, matches.film_index[keep], matches.query_time_s[keep],
                   matches.film_time_s[keep], matches.voter_id[keep])


def without(matches: Matches, films: frozenset[str]) -> np.ndarray:
    """Mask of the rows whose film is not one of films."""
    hidden = [i for i, film in enumerate(matches.film_ids) if film in films]
    return ~np.isin(matches.film_index, hidden)


def peel(matches: Matches, rows: np.ndarray, max_lines: int) -> list[Peeled]:
    """Best line, remove its voters, repeat. rows: the row numbers to start from.

    Stops after max_lines, or when the best line has fewer than MIN_FIT_TIMES
    votes: every line left is then a single frame or hash, not a line.
    """
    found: list[Peeled] = []
    while len(rows) and len(found) < max_lines:
        left = take(matches, rows)
        line = best_line(left)
        if line.votes < MIN_FIT_TIMES:
            break
        near = near_line_mask(left, line, REFIT_RESIDUAL_S)
        voters = np.unique(left.voter_id[near])
        assert len(voters), line
        found.append(Peeled(line, rows[near], voters))
        rows = rows[~np.isin(left.voter_id, voters)]
    return found


def own_span_valid(line: LineVote, first_s: float, last_s: float, film_s: float) -> bool:
    """line_inside_film for the clip times first_s to last_s only."""
    return line_inside_film(line.start_s + line.speed * first_s, line.speed, last_s - first_s,
                            film_s)


def stretched_span(first_s: float, last_s: float, spans: list[tuple[float, float]],
                   clip_s: float) -> tuple[float, float]:
    """The voted span widened to the nearest votes of the other lines, or to the
    clip's ends. With one line it is the whole clip."""
    before = [end for _, end in spans if end < first_s]
    after = [start for start, _ in spans if start > last_s]
    return max(before, default=0.0), min(after, default=clip_s)


@dataclass(frozen=True)
class Pass:
    """What line_rows needs to know about one pass."""

    path: str
    channel: str
    mode: str
    pass_no: int
    ratio: float      # sound: resample factor; clip time = query time / ratio
    total: int
    clip_s: float


def tight_rows(matches: Matches, x: Peeled, tolerance_s: float) -> np.ndarray:
    """x's rows within tolerance_s of its line."""
    return x.rows[near_line_mask(take(matches, x.rows), x.line, tolerance_s)]


def core_span(matches: Matches, rows: np.ndarray, ratio: float) -> tuple[float, float]:
    """Clip times holding the middle 90% of the voters among rows."""
    _, first = np.unique(matches.voter_id[rows], return_index=True)
    low, high = np.percentile(matches.query_time_s[rows][first] / ratio, CORE_PERCENTILES)
    return float(low), float(high)


def line_rows(p: Pass, matches: Matches, peeled: list[Peeled], weights,
              film_seconds: dict[str, float]) -> list[LineRow]:
    """LineRow per peeled line. weights(film index, voters) -> portrait evidence."""
    times = [np.unique(matches.query_time_s[x.rows]) / p.ratio for x in peeled]
    spans = [(float(t[0]), float(t[-1])) for t in times]
    counted = [s for s, t in zip(spans, times) if len(t) >= MIN_FIT_TIMES]
    out = []
    for n, (x, t, (first, last)) in enumerate(zip(peeled, times, spans), 1):
        line = LineVote(x.line.film_id, x.line.start_s, x.line.speed * p.ratio, x.line.votes,
                        x.line.fit)
        film_s = film_seconds[line.film_id]
        low, high = stretched_span(first, last, counted, p.clip_s)
        tight = (tight_rows(matches, x, index.TIGHT_INLIER_TOLERANCE_S) if p.channel == SOUND
                 else x.rows[:0])
        out.append(LineRow(
            p.path, p.channel, p.mode, p.pass_no, n, line.film_id, line.start_s, line.speed,
            line.fit, line.votes, len(x.voters), len(t),
            weights(matches.film_ids.index(line.film_id), x.voters),
            len(np.unique(matches.voter_id[tight])), p.total, first, last,
            *core_span(matches, tight if len(tight) else x.rows, p.ratio), film_s, p.clip_s,
            line_inside_film(line.start_s, line.speed, p.clip_s, film_s),
            own_span_valid(line, first, last, film_s), own_span_valid(line, low, high, film_s)))
    return out


# ---------------------------------------------------------------------------
# Picture
# ---------------------------------------------------------------------------


def other_film_weights(matches: Matches, rows: np.ndarray):
    """f(film index, voters) -> Σ 1 / (1 + the voter's matches in other films),
    counted over rows, as video_index.other_film_matches does."""
    films, voters = matches.film_index[rows], matches.voter_id[rows]

    def score(film: int, wanted: np.ndarray) -> float:
        elsewhere = voters[films != film]
        return float(sum(1.0 / (1 + int((elsewhere == v).sum())) for v in wanted))
    return score


def landed_hashes(lookup: VideoLookup, rows: np.ndarray) -> dict[int, int]:
    """Voting frame -> stored hash of its best match on the line, chosen as
    video_index.count_film_images chooses it (tested equal on one line)."""
    matches, landed = lookup.matches, {}
    for i in rows:
        best = lookup.best[i]
        film_frame = round(float(matches.film_time_s[i]) * media.VIDEO_FPS)
        found = (match_order(best.distance, film_frame, best.window), best.stored)
        voter = int(matches.voter_id[i])
        landed[voter] = min(found, landed.get(voter, found))
    return {voter: stored for voter, (_, stored) in landed.items()}


def film_rows(path: str, mode: str, lookup: VideoLookup, peeled: list[Peeled],
              clip_hash: dict[int, int]) -> list[FilmRow]:
    """Image counts per film, over the frames of all its lines together."""
    landed: dict[str, dict[int, int]] = {}
    for x in peeled:
        landed.setdefault(x.line.film_id, {}).update(landed_hashes(lookup, x.rows))
    return [FilmRow(path, mode, film, len(frames), cluster_count(list(frames.values())),
                    cluster_count([clip_hash[f] for f in frames]))
            for film, frames in sorted(landed.items())]


def measure_picture(conn, path: str, own_films: frozenset[str], film_seconds):
    """(line rows, film rows, hashable frames, clip seconds) for both modes."""
    lookup = video_lookup(conn, path)
    clip_s = lookup.frames / media.VIDEO_FPS
    clip_hash = fb.decode_clip_frames(Path(path)).hash_of
    lines, films = [], []
    for mode, rows in modes(lookup.matches, own_films):
        peeled = peel(lookup.matches, rows, MAX_LINES[PICTURE])
        weights = other_film_weights(lookup.matches, rows)
        p = Pass(path, PICTURE, mode, 0, 1.0, lookup.hashable, clip_s)
        lines += line_rows(p, lookup.matches, peeled, weights, film_seconds)
        films += film_rows(path, mode, lookup, peeled, clip_hash)
    return lines, films, lookup.hashable, clip_s


def modes(matches: Matches, own_films: frozenset[str]):
    """(mode, row numbers): all rows, and for a catalogue clip its films hidden."""
    yield PRESENT, np.arange(len(matches))
    if own_films:
        yield HIDDEN, np.flatnonzero(without(matches, own_films))


# ---------------------------------------------------------------------------
# Sound
# ---------------------------------------------------------------------------


class SoundClip:
    """One decoded clip; every set of hashes is looked up once for both modes."""

    def __init__(self, conn, audio: ClipAudio) -> None:
        self.conn, self.audio = conn, audio
        self._cache: dict[float | None, tuple[float, int, Matches]] = {}

    def matches(self, speed: float | None) -> tuple[float, int, Matches]:
        """(resample ratio, hashes, matches); speed None is step A."""
        if speed not in self._cache:
            if speed is None:
                ratio, hashes = 1.0, clip_hashes(self.audio)
            else:
                up, down = resample_ratio(speed)
                ratio, hashes = up / down, resample_hashes(self.audio.samples, speed)
            self._cache[speed] = (ratio, len(hashes),
                                  index._lookup_matches(self.conn, hashes) if hashes else None)
        return self._cache[speed]

    def confirm_speeds(self, hide: frozenset[str]) -> list[float]:
        """The speeds today's query would confirm (audio_query, steps 2 and 3)."""
        search = search_peaks(self.conn, self.audio.peaks, TAPE_STEP_PCT, hide)
        picks = [] if search is None else aq.pick_candidates(
            search.candidates, aq.CONFIRM_COUNT, aq.CANDIDATE_EXCLUSION_STEPS)
        return [c.speed for _, c in picks if c.k != 0]


def measure_sound(conn, path: str, own_films: frozenset[str], film_seconds, known: dict):
    """(line rows, step A's hash count) for both modes, over every pass.

    known: results of the sounds already measured in this group. Half the dev
    clips repeat a sound exactly (a crop leaves it alone), so they share its lines.
    """
    audio = decode_clip_audio(path)
    if audio is None or not clip_hashes(audio):
        return [], 0
    key = (hashlib.sha256(audio.samples.tobytes()).digest(), own_films)
    if key not in known:
        known[key] = _measure_sound(conn, path, audio, own_films, film_seconds)
    rows, hashes = known[key]
    return [replace(r, path=path) for r in rows], hashes


def _measure_sound(conn, path: str, audio: ClipAudio, own_films: frozenset[str], film_seconds):
    clip, clip_s = SoundClip(conn, audio), len(audio.samples) / media.SAMPLE_RATE_HZ
    out = []
    for mode, hide in ((PRESENT, frozenset()), (HIDDEN, own_films)):
        if mode == HIDDEN and not own_films:
            continue
        speeds: list[float | None] = [None, *clip.confirm_speeds(hide)]
        passes = [sound_pass(clip, path, mode, n, s, hide, clip_s, film_seconds)
                  for n, s in enumerate(speeds)]
        again = refine_speed(clip, speeds, passes)
        if again is not None:
            passes.append(sound_pass(clip, path, mode, len(speeds), again, hide, clip_s,
                                     film_seconds))
        out += [row for rows in passes for row in rows]
    return out, clip.matches(None)[1]


def sound_pass(clip: SoundClip, path: str, mode: str, pass_no: int, speed: float | None,
               hide: frozenset[str], clip_s: float, film_seconds) -> list[LineRow]:
    """The peeled lines of one set of hashes."""
    ratio, total, matches = clip.matches(speed)
    if matches is None:
        return []
    peeled = peel(matches, np.flatnonzero(without(matches, hide)), MAX_LINES[SOUND])
    p = Pass(path, SOUND, mode, pass_no, ratio, total, clip_s)
    return line_rows(p, matches, peeled, lambda film, voters: 0.0, film_seconds)


def refine_speed(clip: SoundClip, speeds, passes: list[list[LineRow]]) -> float | None:
    """Today's one refine (audio_query.refine): the best confirm's own speed, when
    its line is fitted and off by more than REFINE_SLOPE_TOLERANCE; else None."""
    firsts = [(rows[0].tight / rows[0].total, -n) for n, rows in enumerate(passes) if n and rows]
    if not firsts:
        return None
    best = -max(firsts)[1]
    first, ratio = passes[best][0], clip.matches(speeds[best])[0]
    slope = first.speed / ratio
    off = first.fit == aq.FIT_LINE and abs(slope - 1.0) > aq.REFINE_SLOPE_TOLERANCE
    return first.speed if off else None


# ---------------------------------------------------------------------------
# Clips
# ---------------------------------------------------------------------------


def dev_clip(row: evaluate.ManifestRow) -> mm.MultiClip:
    """A dev single-scene clip as a one-scene MultiClip (sound: its distortion)."""
    speed = evaluate.true_speed(row.distortion_type)
    length = CLIP_DURATION_SECONDS / speed
    parts = row.distortion_type.split(evaluate.STACK_SEPARATOR)
    portrait = any(p.startswith("crop916") for p in parts)
    scene = mm.Scene(row.film_id, row.true_start_s, 0.0, length, speed=speed)
    return mm.MultiClip(row.path, mm.ONE_FILM if row.in_catalogue else mm.NEGATIVE, "1",
                        mm.PORTRAIT if portrait else mm.LANDSCAPE,
                        mm.REPLACED if "resound" in parts else mm.ORIGINAL, None,
                        row.in_catalogue, "", row.distortion_type, (scene,))


def load_clips(which: str) -> list[mm.MultiClip]:
    """The practice set, or every clip of the dev split. Never test or real-world."""
    if which == MULTISCENE:
        return mm.load_multiscene()
    return [dev_clip(r) for r in load_manifest(MANIFEST_PATH, mm.SPLIT)]


def baseline(clip: mm.MultiClip, conns) -> tuple[query.ClipAnswer, float]:
    started = time.perf_counter()
    answer = query.query_clip(clip.path, *conns)
    return answer, (time.perf_counter() - started) * 1000.0


def clip_row(clip, answer, ms, frames, hashes, clip_s, pooled_ms) -> ClipRow:
    """answer None: today's answer is read from a saved evaluate CSV instead."""
    cells = ("", None, "", "", None, None, "", None, None)
    if answer is not None:
        f, v, a = answer.fused, answer.video, answer.audio
        cells = (f.film_id or "", f.start_s, f.branch, v.film_id or "", v.start_s, v.score,
                 a.film_id or "", a.start_s, a.score)
    return ClipRow(clip.path.as_posix(), clip_s, clip.orientation == mm.PORTRAIT, frames, hashes,
                   *cells, ms, pooled_ms)


_conns: tuple = ()
_film_seconds: dict[str, float] = {}


def open_worker() -> None:
    """Each process opens its own connections."""
    global _conns, _film_seconds
    _conns = (index.open_db(), open_video_db(VIDEO_DB_PATH))
    _film_seconds = all_film_seconds(_conns[1])


def measure_clip(clip: mm.MultiClip, with_baseline: bool, known: dict):
    """(clip row, line rows, film rows) of one clip. known: see measure_sound."""
    path = clip.path.as_posix()
    answer, ms = baseline(clip, _conns) if with_baseline else (None, None)
    own = frozenset(clip.films) if clip.in_catalogue else frozenset()
    started = time.perf_counter()
    lines, films, frames, clip_s = measure_picture(_conns[1], path, own, _film_seconds)
    sound, hashes = measure_sound(_conns[0], path, own, _film_seconds, known)
    pooled_ms = (time.perf_counter() - started) * 1000.0
    return (clip_row(clip, answer, ms, frames, hashes, clip_s, pooled_ms), lines + sound, films)


def groups_of(clips: list[mm.MultiClip]) -> list[list[mm.MultiClip]]:
    """Clips cut from the same footage together, so that one process sees every
    copy of a sound."""
    groups: dict[tuple, list[mm.MultiClip]] = {}
    for c in clips:
        groups.setdefault(tuple((s.film_id, s.film_start_s) for s in c.scenes), []).append(c)
    return list(groups.values())


def part_of(clips: list[mm.MultiClip], part: str) -> list[mm.MultiClip]:
    """Part 'k/n' of the clips. Whole groups only, dealt out in turn, so every
    part mixes the films and no sound is split over two parts."""
    k, n = (int(x) for x in part.split("/"))
    assert 1 <= k <= n, f"part {part}: k must be 1 to n"
    return [c for g in groups_of(clips)[k - 1::n] for c in g]


def measure_group(job: tuple[list[mm.MultiClip], bool]):
    clips, with_baseline = job
    known: dict = {}
    return [measure_clip(c, with_baseline, known) for c in clips]


def measure_all(clips: list[mm.MultiClip], with_baseline: bool, workers: int):
    """Every clip, in the order given, over a few processes."""
    jobs = [(g, with_baseline) for g in groups_of(clips)]
    done, started = {}, time.perf_counter()
    with ProcessPoolExecutor(workers, initializer=open_worker) as pool:
        for n, results in enumerate(pool.map(measure_group, jobs), 1):
            done.update((r[0].path, r) for r in results)
            if n % PROGRESS_GROUPS == 0 or n == len(jobs):
                print(f"  [{len(done)}/{len(clips)}] {time.perf_counter() - started:.0f} s",
                      file=sys.stderr, flush=True)
    return [done[c.path.as_posix()] for c in clips]


# ---------------------------------------------------------------------------
# CSVs
# ---------------------------------------------------------------------------


def write_rows(path: Path, cls, rows) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([f.name for f in fields(cls)])
        writer.writerows(["" if v is None else v for v in astuple(r)] for r in rows)


def _parse(kind: str, text: str):
    if text == "" and "None" in kind:
        return None
    if kind.startswith("bool"):
        assert text in ("True", "False"), text
        return text == "True"
    return {"str": str, "int": int, "float": float}[kind.split(" ")[0]](text)


def read_rows(path: Path, cls) -> list:
    """The rows write_rows wrote, as cls."""
    kinds = [(f.name, f.type) for f in fields(cls)]
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames or ()) == tuple(n for n, _ in kinds), reader.fieldnames
        return [cls(*(_parse(kind, r[name]) for name, kind in kinds)) for r in reader]


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Measure pooled evidence over several scenes.")
    parser.add_argument("--clips", choices=(MULTISCENE, DEV), required=True)
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument("--every", type=int, default=1, help="only every Nth clip (a quick look)")
    parser.add_argument("--part", default="1/1", help="only part k/n, e.g. 2/6 (own CSVs)")
    parser.add_argument("--out", type=Path, default=None, help="output path without suffix")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    clips = part_of(load_clips(args.clips)[::args.every], args.part)
    missing = [c.path for c in clips if not c.path.exists()]
    if missing:
        print(f"error: {len(missing)} clips are missing, first {missing[0]}\nhelp[1]:\n"
              "  Run `.venv/bin/python scripts/make_multiscene_clips.py`")
        return 1
    stem = args.out or REPORTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M}_ms1_{args.clips}"
    done = measure_all(clips, args.clips == MULTISCENE, args.workers)
    rows = {CLIPS_SUFFIX: (ClipRow, [c for c, _, _ in done]),
            LINES_SUFFIX: (LineRow, [r for _, lines, _ in done for r in lines]),
            FILMS_SUFFIX: (FilmRow, [r for _, _, films in done for r in films])}
    for suffix, (cls, items) in rows.items():
        write_rows(Path(f"{stem}{suffix}"), cls, items)
    print(f"measured: {len(done)} clips ({args.clips})")
    print("\n".join(f"{suffix[1:-4]}: {stem}{suffix} ({len(items)} rows)"
                    for suffix, (_, items) in rows.items()))
    print("help[1]:\n  Run `.venv/bin/python scripts/multiscene_report.py --multiscene <stem> --dev <stem>`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
