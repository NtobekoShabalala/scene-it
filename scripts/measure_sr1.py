#!/usr/bin/env python3
"""Task SR-1: how well is a film found in a screen recording? (measure only)

Run from the project root, in this order. Each step writes its own CSV in reports/:

    scripts/measure_sr1.py --step finder --on design     # to design the finder: no matching
    scripts/measure_sr1.py --step finder --on all        # then once, on everything
    scripts/measure_sr1.py --step views --finder <csv>   # V0 to V4
    scripts/measure_sr1.py --step edges                  # the true box, moved a little
    scripts/measure_sr1.py --step harm --finder <csv>    # ordinary dev clips the finder crops
    scripts/measure_sr1.py --step time                   # seconds per clip, on a quiet Mac

Then scripts/sr1_report.py builds every table from the CSVs.

Views of a recording: V0 the whole screen, V1 the true box, V2 (A, A0) the true box
with its sides filled back to 9:16, V3 the box the finder found, V4 (A, A0) the true
box against the scratch index of scripts/build_sr1_index.py. A crop goes into a
lossless temporary file, which the unchanged matcher reads. The shape of the crop
decides portrait or landscape. Only dev clips are read.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_sr1_index as bi  # noqa: E402  (sibling scripts)
import find_video_box as fv  # noqa: E402
import measure_multiscene as ms  # noqa: E402
import realworld_plan as rp  # noqa: E402
import sr1_manifest as sm  # noqa: E402
from sr1_manifest import Box  # noqa: E402

from sceneit import fusion, index, media, query, scenes  # noqa: E402
from sceneit.config import DEFAULT_SEED  # noqa: E402
from sceneit.manifest import MANIFEST_PATH, load_manifest  # noqa: E402
from sceneit.video_index import (VIDEO_DB_PATH, VideoLookup, open_video_db,  # noqa: E402
                                 result_with_scenes, video_lookup)

V0, V1, V2, V3, V4 = VERSIONS = ("V0", "V1", "V2", "V3", "V4")
REEL_LAYOUTS = ("A", "A0")   # V2 and V4: their box is narrower than 9:16
PRESENT, HIDDEN = ms.PRESENT, ms.HIDDEN
RECORDING, DEV_CLIP = "recording", "dev_clip"

WORKERS = 3                  # processes: 8 GB machine
PROGRESS_JOBS = 10
TIMED_CLIPS = 30
LIMITS = fusion.DEFAULT_THRESHOLDS

# Section 5: how far one edge is moved, as a share of the box's width or height.
EDGE_SHARES = (0.01, 0.02, 0.04)
EDGES = ("left", "right", "top", "bottom")


# ---------------------------------------------------------------------------
# Rows of the CSVs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FinderRow:
    """One cue's answer on one clip. The box is empty unless verdict is 'box'."""

    path: str
    kind: str         # RECORDING or DEV_CLIP
    cue: str
    verdict: str
    x: int | None
    y: int | None
    w: int | None
    h: int | None
    seconds: float    # of the whole finder on this clip, with other work running

    @property
    def box(self) -> Box | None:
        return None if self.x is None else Box(self.x, self.y, self.w, self.h)


@dataclass(frozen=True)
class AnswerRow:
    """One query. x to h: the part of the clip that was shown to the matcher. score:
    what the picture is judged by, 0 for an invalid line. picture_*: the decision from
    the picture alone; fused_*: with the segment's sound (present mode only)."""

    path: str
    version: str
    mode: str
    x: int
    y: int
    w: int
    h: int
    portrait: bool
    film: str
    start_s: float | None
    score: float
    film_images: int | None
    images_ok: bool
    picture_film: str
    picture_start_s: float | None
    picture_several: bool
    fused_film: str
    fused_start_s: float | None
    fused_several: bool
    fused_branch: str
    sound_film: str
    lines: str        # scenes.lines_to_text of the picture's lines


@dataclass(frozen=True)
class View:
    """What to show the matcher: a part of the clip, maybe with its sides filled."""

    box: Box
    fill_to: int | None = None   # V2: width after repeating the outermost columns
    scratch: bool = False        # V4: ask the scratch index


@dataclass(frozen=True)
class Job:
    """One sound and the clips that have it."""

    sound: str                                   # empty: no sound track
    own_film: str                                # empty for an outsider
    clips: tuple[tuple[str, tuple[tuple[str, View], ...]], ...]   # (path, (version, view)...)
    with_hidden: bool


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def full_width(box: Box) -> int:
    """The 9:16 width for the box's height, even on both sides."""
    side = fv.to_even((box.h * 9 / 16 - box.w) / 2)
    return box.w + 2 * side


def views_of(r: sm.Recording, found: Box | None) -> tuple[tuple[str, View], ...]:
    """found: the finder's box, or None when it crops nothing."""
    out = [(V0, View(r.screen)), (V1, View(r.box))]
    if r.layout in REEL_LAYOUTS:
        out.append((V2, View(r.box, fill_to=full_width(r.box))))
    out.append((V3, View(found or r.screen)))
    if r.layout in REEL_LAYOUTS:
        out.append((V4, View(r.box, scratch=True)))
    return tuple(out)


def moved_edge(box: Box, edge: str, share: float) -> Box:
    """box with one edge moved out (share above 0) or in (below 0), in even pixels."""
    side = box.w if edge in ("left", "right") else box.h
    step = max(2, fv.to_even(abs(share) * side)) * (1 if share > 0 else -1)
    if edge == "left":
        return Box(box.x - step, box.y, box.w + step, box.h)
    if edge == "right":
        return Box(box.x, box.y, box.w + step, box.h)
    if edge == "top":
        return Box(box.x, box.y - step, box.w, box.h + step)
    return Box(box.x, box.y, box.w, box.h + step)


def inside(box: Box, screen: Box) -> bool:
    return (box.x >= 0 and box.y >= 0 and box.x + box.w <= screen.w
            and box.y + box.h <= screen.h)


def edge_views(r: sm.Recording) -> tuple[tuple[str, View], ...]:
    """C and G: every move that stays on the screen. B: only its bottom edge outwards, the
    one outward move a portrait clip allows."""
    out = []
    for edge in EDGES:
        for share in [sign * s for s in EDGE_SHARES for sign in (-1, 1)]:
            box = moved_edge(r.box, edge, share)
            wanted = r.layout in ("C", "G") or (r.layout == "B" and edge == "bottom" and share > 0)
            if wanted and inside(box, r.screen):
                out.append((f"{edge}{share * 100:+.0f}", View(box)))
    return tuple(out)


def crop_filter(view: View) -> str:
    box = view.box
    text = f"crop={box.w}:{box.h}:{box.x}:{box.y}"
    if view.fill_to is None:
        return text
    side = (view.fill_to - box.w) // 2
    return (f"{text},pad={view.fill_to}:{box.h}:{side}:0,"
            f"fillborders=left={side}:right={side}:mode=smear")


def make_crop(clip: str, view: View, out: Path) -> None:
    """The view of clip as a lossless file."""
    sm.check_free_space()
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", clip, "-map", "v:0", "-vf",
         crop_filter(view), "-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", str(out)],
        capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg could not crop {clip}: {result.stderr.strip()}")


# ---------------------------------------------------------------------------
# One query
# ---------------------------------------------------------------------------


def without_films(lookup: VideoLookup, films: frozenset[str]) -> VideoLookup:
    """The lookup as if films were not indexed (what exclude_films does), without
    asking the index again."""
    keep = np.flatnonzero(ms.without(lookup.matches, films))
    return replace(lookup, matches=scenes.take(lookup.matches, keep),
                   windows=tuple(lookup.windows[i] for i in keep),
                   best=tuple(lookup.best[i] for i in keep))


def decision(audio: query.PathResult, video: query.PathResult, portrait: bool,
             audio_conn=None) -> tuple[str, float | None, bool, str]:
    """(film, start, several scenes, branch), by the matcher's own functions."""
    if audio.search is not None:
        audio = query.with_sound_lines(audio_conn, audio, video, portrait, LIMITS)
    fused = query.fuse_results(audio, video, portrait, LIMITS)[1]
    several = query.several_scenes(audio, video, fused.film, portrait, LIMITS)
    return fused.film or "", None if several else fused.start_s, several, fused.branch


NO_SOUND = query.path_result(None, eligible=True, latency_ms=0.0)


def answer_row(path: str, version: str, mode: str, view: View, lookup: VideoLookup, conn,
               audio: query.PathResult, audio_conn) -> AnswerRow:
    video = query.path_result(result_with_scenes(conn, lookup), eligible=True, latency_ms=0.0)
    portrait = lookup.portrait
    judged = query.path_answer(query.VIDEO, video, portrait, LIMITS)
    picture = decision(NO_SOUND, video, portrait)
    fused = decision(audio, video, portrait, audio_conn) if mode == PRESENT else ("", None, False, "")
    sound = query.path_answer(query.AUDIO, audio, portrait, LIMITS)
    return AnswerRow(
        path, version, mode, *view.box, portrait, video.film or "", video.start_s,
        query.judged_score(judged.score, judged.line_valid), video.film_images, judged.images_ok,
        *picture[:3], *fused, (sound.film or "") if sound.clears() else "",
        scenes.lines_to_text(video.lines))


_conns: dict = {}


def open_worker(need_scratch: bool) -> None:
    """Each process opens its own connections."""
    _conns["audio"], _conns[False] = index.open_db(), open_video_db(VIDEO_DB_PATH)
    if need_scratch:
        _conns[True] = open_video_db(bi.INDEX_PATH)


def look_up(clip: str, view: View, temp: Path) -> VideoLookup:
    width, height = media.video_size(clip)
    if view.fill_to is None and view.box == Box(0, 0, width, height):
        return video_lookup(_conns[view.scratch], clip)
    crop = temp / "crop.mkv"
    make_crop(clip, view, crop)
    try:
        return video_lookup(_conns[view.scratch], crop)
    finally:
        crop.unlink()


def run_job(job: Job) -> list[AnswerRow]:
    """Every view of every clip of one job. Equal views of a clip are asked once."""
    audio = NO_SOUND
    if job.sound:
        audio = query.audio_path(_conns["audio"], Path(job.sound), LIMITS.audio)
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        for path, views in job.clips:
            known: dict[View, VideoLookup] = {}
            for version, view in views:
                if view not in known:
                    known[view] = look_up(path, view, Path(temp))
                conn, lookup = _conns[view.scratch], known[view]
                rows.append(answer_row(path, version, PRESENT, view, lookup, conn, audio,
                                       _conns["audio"]))
                if job.with_hidden and job.own_film:
                    hidden = without_films(lookup, frozenset({job.own_film}))
                    rows.append(answer_row(path, version, HIDDEN, view, hidden, conn, audio, None))
    return rows


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------


def spread(tasks: list, run, initializer=None, initargs=()) -> list:
    """run(task) for every task over a few processes, in order, with progress."""
    out, started = [], time.perf_counter()
    with ProcessPoolExecutor(WORKERS, initializer=initializer, initargs=initargs) as pool:
        for n, result in enumerate(pool.map(run, tasks), 1):
            out.append(result)
            if n % PROGRESS_JOBS == 0 or n == len(tasks):
                print(f"  [{n}/{len(tasks)}] {time.perf_counter() - started:.0f} s",
                      file=sys.stderr, flush=True)
    return out


def finder_rows(task: tuple[str, str]) -> list[FinderRow]:
    path, kind = task
    started = time.perf_counter()
    found = fv.find_box(path)
    seconds = round(time.perf_counter() - started, 3)
    return [FinderRow(path, kind, cue, f.verdict, *(f.box or (None,) * 4), seconds)
            for cue, f in found.items()]


def finder_tasks(recordings: list[sm.Recording], on: str) -> list[tuple[str, str]]:
    """'design': the design set and the plain dev clips of the same segments. Never
    layouts B and H, and never a held-out segment. 'all': everything."""
    rows = load_manifest(MANIFEST_PATH, sm.SPLIT)
    if on == "design":
        recordings = sm.design_set(recordings)
        design = {(r.film_id, r.true_start_s) for r in recordings}
        rows = [r for r in rows if (r.film_id, r.true_start_s) in design]
    return ([(r.path, RECORDING) for r in recordings]
            + [(r.path.as_posix(), DEV_CLIP) for r in rows])


def found_boxes(csv_path: Path) -> dict[str, Box | None]:
    """clip -> the combined cue's box, or None when it crops nothing."""
    return {r.path: r.box for r in ms.read_rows(csv_path, FinderRow) if r.cue == fv.COMBINED}


def recording_jobs(recordings: list[sm.Recording], views_for, with_hidden: bool) -> list[Job]:
    """One job per segment, so that its sound is asked once."""
    by_segment: dict[str, list[sm.Recording]] = {}
    for r in recordings:
        by_segment.setdefault(r.segment, []).append(r)
    jobs = []
    for some in by_segment.values():
        clips = tuple((r.path, views_for(r)) for r in some if views_for(r))
        if clips:
            jobs.append(Job(some[0].sound, some[0].film_id if some[0].in_catalogue else "", clips,
                            with_hidden))
    return jobs


def harm_jobs(boxes: dict[str, Box | None]) -> list[Job]:
    """The dev clips the finder crops, each with its own sound."""
    jobs = []
    for row in load_manifest(MANIFEST_PATH, sm.SPLIT):
        path = row.path.as_posix()
        if boxes[path] is not None:
            jobs.append(Job(path if media.has_audio(path) else "",
                            row.film_id if row.in_catalogue else "",
                            ((path, ((V3, View(boxes[path])),)),), False))
    return jobs


def index_checksums() -> dict[str, str]:
    """The indexes must be the same files before and after a run."""
    out = {}
    for path in (index.DB_PATH, VIDEO_DB_PATH):
        with Path(path).open("rb") as fh:
            out[str(path)] = hashlib.file_digest(fh, "sha256").hexdigest()
    return out


def ask(jobs: list[Job]) -> list[AnswerRow]:
    before = index_checksums()
    scratch = any(view.scratch for j in jobs for _, views in j.clips for _, view in views)
    rows = [row for some in spread(jobs, run_job, open_worker, (scratch,)) for row in some]
    assert index_checksums() == before, "an index file changed during the run"
    return rows


def time_lines(recordings: list[sm.Recording], seed: int) -> list[str]:
    """The finder alone, one clip after another."""
    load = os.getloadavg()[0]
    picks = np.random.default_rng(seed).choice(len(recordings), TIMED_CLIPS, replace=False)
    seconds = [finder_rows((recordings[int(i)].path, RECORDING))[0].seconds for i in picks]
    return [f"finder_s: median {np.median(seconds):.2f} p90 {np.quantile(seconds, 0.9):.2f} "
            f"n={len(seconds)}", f"load_before: {load:.1f} on {os.cpu_count()} cores"]


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Measure the practice screen recordings.")
    parser.add_argument("--step", choices=("finder", "views", "edges", "harm", "time"), required=True)
    parser.add_argument("--on", choices=("design", "all"), default="design", help="finder only")
    parser.add_argument("--finder", type=Path, help="CSV of '--step finder --on all'")
    parser.add_argument("--part", default="1/1", help="only part k/n of the jobs, e.g. 2/4")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=None, help="output CSV")
    args = parser.parse_args(argv)
    if args.step in ("views", "harm") and args.finder is None:
        parser.error(f"--step {args.step} needs --finder <csv>")
    return args


def part_of(jobs: list, part: str) -> list:
    k, n = (int(x) for x in part.split("/"))
    assert 1 <= k <= n, f"part {part}: k must be 1 to n"
    return jobs[k - 1::n]


def run_step(args: argparse.Namespace, recordings: list[sm.Recording]) -> tuple[type, list]:
    if args.step == "finder":
        tasks = part_of(finder_tasks(recordings, args.on), args.part)
        return FinderRow, [row for rows in spread(tasks, finder_rows) for row in rows]
    if args.step == "edges":
        jobs = recording_jobs([r for r in recordings if r.in_catalogue], edge_views, False)
    else:
        boxes = found_boxes(args.finder)
        jobs = (harm_jobs(boxes) if args.step == "harm" else
                recording_jobs(recordings, lambda r: views_of(r, boxes[r.path]), True))
    return AnswerRow, ask(part_of(jobs, args.part))


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        recordings = ms.read_rows(sm.MANIFEST_PATH, sm.Recording)
        if args.step == "time":
            print("\n".join(time_lines(recordings, args.seed)))
            return 0
        cls, rows = run_step(args, recordings)
        name = f"{args.step}_{args.on}" if args.step == "finder" else args.step
        name += "" if args.part == "1/1" else "_part" + args.part.replace("/", "of")
        out = args.out or ms.REPORTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M}_sr1_{name}.csv"
        ms.write_rows(out, cls, rows)
    except (OSError, KeyError, ValueError, AssertionError, RuntimeError) as exc:
        return rp.print_error(str(exc), "Fix the cause, then run this step again")
    print(f"step: {args.step}\nrows: {len(rows)}\ncsv: {out}")
    print("help[1]:\n  Run `.venv/bin/python scripts/sr1_report.py --help`")
    return 0


if __name__ == "__main__":
    sys.exit(main())
