#!/usr/bin/env python3
"""Make the practice screen recordings from dev clips (task SR-1).

Run from the project root:

    .venv/bin/python scripts/make_sr1_recordings.py --manifest-only
    caffeinate -i .venv/bin/python scripts/make_sr1_recordings.py
    .venv/bin/python scripts/preview_sr1.py

Sources are existing dev clips: crop916c for the portrait layouts, clean for the
landscape ones. The manifest (data/sr1/manifest.csv) is written before any clip and
holds every parameter and the true box. The clips have no sound track; each segment
gets one re-encoded sound file, because the layout cannot change the sound. Existing
files are kept unless --rebuild. Stops at 1 GB of clips, or below 4 GB of free disk.
No matching happens here.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_realworld_clips as mr  # noqa: E402  (sibling scripts)
import measure_multiscene as ms  # noqa: E402
import realworld_plan as rp  # noqa: E402
import sr1_manifest as sm  # noqa: E402
import sr1_screens as ss  # noqa: E402
from build_clips import film_licence  # noqa: E402

from sceneit import media  # noqa: E402
from sceneit.config import DEFAULT_SEED  # noqa: E402
from sceneit.ingest import CLIP_DURATION_SECONDS  # noqa: E402
from sceneit.seeding import clip_rng  # noqa: E402

PLACE_STREAM, LOOK_STREAM = "sr1:place", "sr1:look"
WORKERS = 3               # ffmpeg runs at once: 8 GB machine
FFMPEG_THREADS = 2        # per decoder, filter graph and encoder; by default each takes every core
ENCODE_TIMEOUT_S = 120
PROGRESS_CLIPS = 50

# Layout A shows a 9:16 clip this tall and cuts what does not fit the screen's width.
REEL_CLIP_SIZE = (mr.even(ss.REEL_HEIGHT * 9 / 16), ss.REEL_HEIGHT)
# The background is blurred at 1/4 size: it looks the same and is much faster.
BLUR_SHRINK = 4

# A film's own black border: rows or columns whose brightest pixels stay this dark in
# every sampled frame. As measured for the plan.
BORDER_GREY_MAX = 40
BORDER_PERCENTILE = 99
BORDER_FPS = 2
BORDER_STEP = 4     # look at every 4th pixel along the row or column: enough, and faster
# Films with a border to measure: the three catalogue films, and one outsider with side bars.
MEASURED_FILMS = sm.BORDER_FILMS + ("night_of_the_living_dead",)

Borders = tuple[float, float, float, float]   # left, right, top, bottom, as shares
NO_BORDERS: Borders = (0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Job:
    """One clip to make."""

    recording: sm.Recording
    where: ss.Place
    look: dict


# ---------------------------------------------------------------------------
# The films' own borders
# ---------------------------------------------------------------------------


def leading_dark(brightness: np.ndarray) -> int:
    """How many values from the start are all at most BORDER_GREY_MAX."""
    bright = np.flatnonzero(brightness > BORDER_GREY_MAX)
    return int(bright[0]) if len(bright) else 0


def clip_borders(path: Path) -> Borders:
    width, height = media.video_size(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "v:0", "-vf",
                          f"fps={BORDER_FPS},format=gray", "-f", "rawvideo", "pipe:1"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, height, width)
    rows = np.percentile(frames[:, :, ::BORDER_STEP], BORDER_PERCENTILE, axis=(0, 2))
    columns = np.percentile(frames[:, ::BORDER_STEP], BORDER_PERCENTILE, axis=(0, 1))
    return (leading_dark(columns) / width, leading_dark(columns[::-1]) / width,
            leading_dark(rows) / height, leading_dark(rows[::-1]) / height)


def film_borders(clips: list[Path]) -> Borders:
    """The smallest border over the clips: a dark scene can only make one look wider."""
    with ThreadPoolExecutor(WORKERS) as pool:
        return tuple(min(edge) for edge in zip(*pool.map(clip_borders, clips)))


def inner_box(box: sm.Box, borders: Borders) -> sm.Box:
    left, right, top, bottom = borders
    x, y = round(box.w * left), round(box.h * top)
    return sm.Box(box.x + x, box.y + y, box.w - x - round(box.w * right),
                  box.h - y - round(box.h * bottom))


def all_borders(segments: list[sm.Segment]) -> dict[tuple[str, bool], Borders]:
    """(film, is portrait source) -> its borders, for MEASURED_FILMS."""
    return {(film, portrait): film_borders([s.portrait if portrait else s.clean
                                            for s in segments if s.film_id == film])
            for film in MEASURED_FILMS for portrait in (False, True)}


# ---------------------------------------------------------------------------
# Jobs and manifest
# ---------------------------------------------------------------------------


def make_job(layout: str, segment: sm.Segment, size: mr.Size, sound: str,
             borders: Borders, seed: int) -> Job:
    path = (sm.CLIPS_DIR / f"{layout}_{segment.name}.mp4").as_posix()
    where = ss.place(layout, clip_rng(path, seed, PLACE_STREAM), size)
    look = ss.draw_look(layout, clip_rng(path, seed, LOOK_STREAM))
    box, inner = where.box, inner_box(where.box, borders)
    recording = sm.Recording(
        path, layout, segment.film_id, segment.start_s, segment.in_catalogue, sm.SPLIT,
        segment.half, segment.source(layout).as_posix(), sound, *where.screen, *box, *inner,
        box.y, where.above_fill, where.screen[1] - box.y - box.h, where.below_fill,
        json.dumps({"seed": seed} | look), film_licence(segment.film_id))
    return Job(recording, where, look)


def plan_jobs(segments: list[sm.Segment], seed: int) -> list[Job]:
    borders = all_borders(segments)
    with ThreadPoolExecutor(WORKERS) as pool:   # an ffprobe each, so a few at a time
        has_audio = list(pool.map(lambda s: media.has_audio(s.clean), segments))
        shown = list(pool.map(lambda s: mr.ck.source_sizes(s.clean)[-1], segments))
    sound = {s.name: (sm.SOUNDS_DIR / f"{s.name}.m4a").as_posix() if has else ""
             for s, has in zip(segments, has_audio)}
    sizes = {s.clean: size for s, size in zip(segments, shown)}
    return [make_job(layout, s, sizes[s.clean], sound[s.name],
                     borders.get((s.film_id, layout in sm.PORTRAIT_LAYOUTS), NO_BORDERS), seed)
            for layout, s in sm.clip_list(segments, seed)]


def write_manifest(jobs: list[Job], rebuild: bool, path: Path = sm.MANIFEST_PATH) -> None:
    """Refuse to change the manifest under clips that were made from another one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.part")
    ms.write_rows(part, sm.Recording, [j.recording for j in jobs])
    if path.exists() and path.read_bytes() != part.read_bytes() and not rebuild:
        part.unlink()
        raise RuntimeError(f"{path} was written from another plan; pass --rebuild to replace the set")
    part.replace(path)


# ---------------------------------------------------------------------------
# ffmpeg (graphs are plain strings)
# ---------------------------------------------------------------------------


def grey_hex(grey: int) -> str:
    return "0x" + f"{grey:02x}" * 3


def front_picture(layout: str, box: sm.Box) -> str:
    """The clip as displayed: A cuts a 9:16 clip to the screen's width."""
    if layout in ("A", "A0"):
        width, height = REEL_CLIP_SIZE
        return (f"scale={width}:{height},setsar=1,"
                f"crop={box.w}:{box.h}:{(width - box.w) // 2}:0")
    return f"scale={box.w}:{box.h},setsar=1"


def blurred_behind(where: ss.Place, sigma: float) -> str:
    """[front0] -> [picture]: the clip over an enlarged, blurred copy that fills the player."""
    box, (width, height) = where.box, (where.screen[0], where.player_h)
    small_w, small_h = mr.even(width / BLUR_SHRINK), mr.even(height / BLUR_SHRINK)
    wide = max(small_w, mr.even(box.w * small_h / box.h))
    return (f"[front0]split=2[back][front];[back]scale={wide}:{small_h},crop={small_w}:{small_h},"
            f"gblur=sigma={sigma / BLUR_SHRINK:.2f},scale={width}:{height}:flags=bicubic,setsar=1"
            f"[blurred];[blurred][front]overlay={box.x}:{box.y}[picture]")


def screen_graph(job: Job, has_overlay: bool) -> str:
    """Input 0 (the clip) and input 1 (the overlay picture, if any) -> [v]."""
    where, layout = job.where, job.recording.layout
    (width, height), box = where.screen, where.box
    parts = [f"[0:v]fps={rp.EXPORT_FPS}:start_time=0,{front_picture(layout, box)}"]
    if layout in ss.BLURRED_LAYOUTS:
        parts = [parts[0] + "[front0]", blurred_behind(where, job.look["blur_sigma"])]
        chain = f"[picture]pad={width}:{height}:0:0:{grey_hex(where.ground)}"
    else:
        chain = parts.pop() + f",pad={width}:{height}:{box.x}:{box.y}:{grey_hex(where.ground)}"
    for top, bar_h, grey in where.bars:
        chain += f",drawbox=x=0:y={top}:w={width}:h={bar_h}:color={grey_hex(grey)}:t=fill"
    parts.append(chain + "[screen]")
    last = "screen"
    if has_overlay:
        parts.append(f"[{last}][1:v]overlay=0:0[drawn]")
        last = "drawn"
    if "progress" in job.look:
        parts.append(progress_graph(where, job.look["progress"], last))
        last = "moved"
    frames = round(CLIP_DURATION_SECONDS * rp.EXPORT_FPS)
    parts.append(f"[{last}]format={mr.PIXEL_FORMAT},tpad=stop_mode=clone:stop_duration=1,"
                 f"trim=end_frame={frames},setpts=PTS-STARTPTS[v]")
    return ";".join(parts)


def progress_graph(where: ss.Place, progress: list[float], last: str) -> str:
    """[last] -> [moved]: a white line that grows from the left, by sliding in."""
    width, (start, end) = where.screen[0], progress
    speed = (end - start) / CLIP_DURATION_SECONDS
    return (f"color=c=white:s={width}x{ss.PROGRESS_PX}:r={rp.EXPORT_FPS}[line];"
            f"[{last}][line]overlay=x='{width}*({start:g}+{speed:g}*t)-{width}'"
            f":y={ss.progress_top(where)}[moved]")


def ffmpeg_command(job: Job, overlay: Path | None, out: Path) -> list[str]:
    threads = str(FFMPEG_THREADS)
    command = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-filter_complex_threads", threads,
               "-threads", threads, "-i", job.recording.source]
    if overlay is not None:
        command += ["-i", str(overlay)]
    return command + ["-filter_complex", screen_graph(job, overlay is not None), "-map", "[v]",
                      "-c:v", "libx264", "-threads", threads, "-preset", mr.X264_PRESET,
                      "-crf", str(job.look["crf"]),
                      "-movflags", "+faststart", str(out)]


def sound_command(source: str, out: Path) -> list[str]:
    """The segment's own sound, encoded once more, as a phone does when it records."""
    return ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", source, "-map", "0:a:0",
            "-c:a", "aac", "-b:a", mr.AUDIO_BITRATE, "-ar", str(mr.AUDIO_RATE_HZ),
            "-ac", str(mr.AUDIO_CHANNELS), str(out)]


def run_to(out: Path, command_for) -> None:
    """Run command_for(part file), then move the part file to out: a failed run leaves nothing."""
    mr.assert_outside_raw(out)
    sm.check_free_space()
    part = out.with_name(f".{out.stem}.part{out.suffix}")
    result = subprocess.run(command_for(part), capture_output=True, text=True,
                            timeout=ENCODE_TIMEOUT_S)
    if result.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed on {out.name}: {result.stderr.strip()}")
    part.replace(out)


def make_clip(job: Job, temp: Path) -> None:
    out = Path(job.recording.path)
    picture, overlay = ss.overlay_picture(job.recording.layout, job.where, job.look), None
    if picture is not None:
        overlay = temp / f"{out.stem}.png"
        assert cv2.imwrite(str(overlay), picture), overlay
    run_to(out, lambda part: ffmpeg_command(job, overlay, part))


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------


def run_all(tasks: list, make) -> None:
    """make(task) for every task, WORKERS at once; the first failure stops the rest."""
    with ThreadPoolExecutor(WORKERS) as pool:
        try:
            for n, _ in enumerate(pool.map(make, tasks), 1):
                if n % PROGRESS_CLIPS == 0 or n == len(tasks):
                    print(f"  [{n}/{len(tasks)}]", file=sys.stderr, flush=True)
                if mr.set_bytes(sm.CLIPS_DIR) > sm.MAX_SET_BYTES:
                    raise RuntimeError(f"{sm.CLIPS_DIR} passed {sm.MAX_SET_BYTES / 1e6:.0f} MB; stopped")
        except Exception:
            pool.shutdown(cancel_futures=True)
            raise


def make_set(jobs: list[Job], segments: list[sm.Segment], rebuild: bool) -> tuple[int, int]:
    """Make the missing clips and sounds; returns how many of each were made."""
    for folder in (sm.CLIPS_DIR, sm.SOUNDS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    clips = [j for j in jobs if rebuild or not Path(j.recording.path).exists()]
    clean = {s.name: s.clean.as_posix() for s in segments}
    sounds = {j.recording.sound: clean[j.recording.segment] for j in jobs if j.recording.sound}
    sounds = {out: src for out, src in sounds.items() if rebuild or not Path(out).exists()}
    with tempfile.TemporaryDirectory() as temp:
        run_all(clips, lambda job: make_clip(job, Path(temp)))
    run_all(list(sounds.items()),
            lambda pair: run_to(Path(pair[0]), lambda part: sound_command(pair[1], part)))
    return len(clips), len(sounds)


def summary_lines(jobs: list[Job]) -> list[str]:
    rows = []
    for layout in sm.LAYOUTS:
        some = [j.recording for j in jobs if j.recording.layout == layout]
        halves = Counter((r.in_catalogue, r.half) for r in some)
        rows.append(f"{layout},{len(some)}," + ",".join(
            str(halves[known, half]) for known in (True, False) for half in (sm.DESIGN, sm.HELD_OUT)))
    return rp.table("layouts", "layout,clips,catalogue_design,catalogue_held_out,"
                               "outsider_design,outsider_held_out", rows)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Make the practice screen recordings.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--manifest-only", action="store_true", help="write the manifest, make no clip")
    parser.add_argument("--rebuild", action="store_true", help="make existing files again")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        sm.check_free_space()
        segments = sm.load_segments(args.seed)
        jobs = plan_jobs(segments, args.seed)
        write_manifest(jobs, args.rebuild)
        lines = [f"recordings: {sm.MANIFEST_PATH} seed={args.seed} clips={len(jobs)} "
                 f"segments={len(segments)}", *summary_lines(jobs)]
        if not args.manifest_only:
            clips, sounds = make_set(jobs, segments, args.rebuild)
            lines += [f"clips_made: {clips} (skipped {len(jobs) - clips})", f"sounds_made: {sounds}",
                      f"set_mb: {mr.set_bytes(sm.CLIPS_DIR) / 1e6:.1f}"]
    except (OSError, ValueError, AssertionError, RuntimeError, subprocess.SubprocessError) as exc:
        return rp.print_error(str(exc), "Fix the cause, then run this again (made clips are kept)")
    print("\n".join(lines + ["help[1]:", "  Run `.venv/bin/python scripts/preview_sr1.py`"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
