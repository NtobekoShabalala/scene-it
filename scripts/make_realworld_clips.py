#!/usr/bin/env python3
"""Make the real-world clips by script (docs/real_world_set.md, Change 2026-12-03).

Run from the project root:

    .venv/bin/python scripts/make_realworld_clips.py            # make the missing clips
    .venv/bin/python scripts/make_realworld_clips.py --rebuild  # make every clip again

For each row of data/realworld/manifest.csv, one ffmpeg run cuts
[true_start, true_start + source span] from the film in data/raw/ and applies
the row's recipe. The cut seeks on the input side SEEK_PRE_ROLL_S early, then
`trim` keeps the frames (and `atrim` the samples) from the exact start by
timestamp, and re-encodes. The early seek matters for the DVD file, where a
seek straight to the start landed up to 0.28 s late.

Every edit parameter is drawn with the seed per clip and written into the
row's `notes` before any clip is made; the other columns are left as they are.
data/raw/ is only read. A frozen set (docs/realworld_checksums.txt exists) is
never touched.

The edits are this script's own on purpose: it must never import
sceneit.distort or anything that matches (tests/test_make_realworld_clips.py
asserts it). The set is sealed: nothing here, or run on its output, may query.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_realworld_set as ck  # noqa: E402  (sibling scripts)
import realworld_plan as rp  # noqa: E402

from sceneit.config import DEFAULT_SEED  # noqa: E402
from sceneit.ingest import MARGIN_SECONDS, RAW_DIR, film_duration, raw_film_path  # noqa: E402
from sceneit.seeding import clip_rng  # noqa: E402

# Written at the start of this script's part of `notes`; bump it if an edit changes.
GENERATOR = "gen v1"
NOTES_JOIN = " | "   # between a note written by hand and this script's part
PARAM_JOIN = "; "    # between parameters
EDIT_STREAM = "make_realworld_clips"
MUSIC_STREAM = "make_realworld_clips:music"

PORTRAIT_SIZE = rp.EXPORT_SIZES[rp.PORTRAIT]
LANDSCAPE_MAX = rp.EXPORT_SIZES[rp.LANDSCAPE]
CROP_RATIO = (9, 16)  # width : height of the portrait crop

# The cut. ffmpeg's input-side seek landed 0.17-0.28 s late in the DVD file
# (felix_busts_a_bubble.mpg, measured 2026-12-03), dropping the first frames.
# So the seek starts this much early and `trim` keeps frames from the exact
# start by timestamp; a late seek then only costs pre-roll.
SEEK_PRE_ROLL_S = 2.0
READ_SLACK_S = 1.0  # read past the span, so `trim`, not the read limit, ends the clip

# Encoder. Phones and re-post apps export at middling quality: CRF 23 is
# x264's default, 28 visibly soft. veryfast is close to a phone's hardware
# encoder in efficiency, and quick on this machine.
CRF_RANGE = (23, 28)
X264_PRESET = "veryfast"
PIXEL_FORMAT = "yuv420p"
AUDIO_RATE_HZ = 44100   # what phones and editors export
AUDIO_CHANNELS = 2
AUDIO_BITRATE = "128k"

# Crop positions are the crop's left edge as a fraction of the free width
# (frame width minus crop width): 0 = left edge, 1 = right edge.
CENTRE = 0.5
OFF_CENTRE_RANGES = ((0.05, 0.30), (0.70, 0.95))  # clearly off-centre, never at the very edge
PAN_EXTENT = (0.4, 1.0)  # how much of the free width a pan crosses: slow to full sweep

# R4: sigma of the background blur, in pixels of the 1080x1920 frame. 20 is
# clearly blurred, 40 leaves only colour patches; both are common.
BLUR_SIGMA = (20, 40)

# R3: light filters, mild on purpose ("light filter allowed").
LIGHT_FILTERS = {
    "none": "",
    "warm": "colorbalance=rm=0.06:bm=-0.06",
    "cool": "colorbalance=rm=-0.06:bm=0.06",
    "faded": "eq=contrast=0.9:brightness=0.03:saturation=0.85",
    "vivid": "eq=contrast=1.05:saturation=1.2",
}
# R5: strong grades named in the spec. Sepia is the usual sepia-tone matrix
# (docs/notes.md); the others are eq / colorbalance settings set by eye.
GRADES = {
    "sepia": "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131",
    "high_contrast": "eq=contrast=1.6:saturation=1.4",
    "teal_orange": "colorbalance=rs=-0.25:bs=0.25:rh=0.2:gh=0.05:bh=-0.2,eq=saturation=1.3",
    "night": "eq=brightness=-0.18:contrast=1.15:saturation=0.45:gamma=0.85,"
             "colorbalance=bs=0.25:bm=0.15",
}
# R7: mild grade (eq brightness, contrast, saturation), caption and watermark.
MILD_BRIGHTNESS = (0.0, 0.04)
MILD_CONTRAST = (1.0, 1.08)
MILD_SATURATION = (1.05, 1.15)
CAPTIONS = (
    "wait for it...",
    "this scene never gets old",
    "no one talks about this part",
    "watch till the end",
    "the best scene in the film",
    "I can't stop rewatching this",
)
HANDLES = ("@username", "@film.reposts", "@clips_daily_01", "@old.movie.vault")
EDGES = ("top", "bottom")
SIDES = ("left", "right")
CAPTION_HEIGHT = 0.06    # caption letter height, share of the frame height
WATERMARK_HEIGHT = 0.035
CAPTION_MAX_WIDTH = 0.9  # share of the frame width
WATERMARK_MAX_WIDTH = 0.4
TEXT_MARGIN = 0.05       # distance from the frame edge, share of the height
TEXT_FONT = cv2.FONT_HERSHEY_DUPLEX
OPAQUE = 255
WATERMARK_ALPHA = 170    # a watermark is semi-transparent

# Music (R3, R5): the scores of this set's negative films, never indexed.
MUSIC_FILMS = tuple(film for films in rp.NEGATIVE_GROUPS.values() for film in films)
# Distance from any negative clip's span: the same 10 s a clip keeps from queried footage.
MUSIC_MARGIN_S = 10.0
MUSIC_OPENING_S = MARGIN_SECONDS  # skip the opening titles, as the catalogue does
SILENCE_NOISE_DB = -50         # silencedetect threshold
SILENCE_MIN_S = 1.0            # a quiet second inside an excerpt fails it
MIN_MUSIC_RMS_DBFS = -40.0     # quieter than this is not a usable soundtrack
MUSIC_TRIES = 20

# Stop before the clips folder grows past this (free disk was about 9 GB).
MAX_SET_BYTES = 2 * 1024 ** 3
BYTES_PER_MB = 1024 ** 2

Span = rp.Span
Size = tuple[int, int]


@dataclass(frozen=True)
class Level:
    """What ffmpeg measured on one music excerpt."""

    rms_dbfs: float
    peak_dbfs: float
    silences: int


@dataclass(frozen=True)
class Music:
    """One excerpt of a negative film's score."""

    film_id: str
    start_s: float
    length_s: float
    rms_dbfs: float
    peak_dbfs: float


@dataclass(frozen=True)
class Edit:
    """Every seeded choice of one clip; None where the recipe has no such choice."""

    crf: int
    crop: tuple[str, float, float] | None = None   # (mode, x_from, x_to)
    light_filter: str | None = None
    blur_sigma: int | None = None
    grade: str | None = None
    pitch_kept: bool | None = None
    caption: tuple[str, str] | None = None          # (text, edge)
    watermark: tuple[str, str] | None = None        # (text, corner)
    mild_eq: tuple[float, float, float] | None = None  # brightness, contrast, saturation
    music: Music | None = None


@dataclass(frozen=True)
class Source:
    """One film of data/raw/ as the generator needs it."""

    path: Path
    size: Size     # display size, square pixels, even
    end_s: float   # music is taken from before here


@dataclass(frozen=True)
class Job:
    """One clip to make: the manifest row, its source span and its edit."""

    row: ck.Row
    source: Source
    span_s: float              # seconds of source film
    edit: Edit
    music_path: Path | None = None

    @property
    def length_s(self) -> float:
        """Seconds of clip."""
        return self.span_s / self.row.speed

    @property
    def pre_roll_s(self) -> float:
        """How far before the start the input seek goes."""
        return min(SEEK_PRE_ROLL_S, self.row.true_start_s)


# ---------------------------------------------------------------------------
# Seeded choices
# ---------------------------------------------------------------------------


def draw_int(rng: np.random.Generator, bounds: tuple[int, int]) -> int:
    return int(rng.integers(bounds[0], bounds[1] + 1))


def draw_float(rng: np.random.Generator, bounds: tuple[float, float]) -> float:
    """Rounded to 3 decimals, so the notes hold exactly the value used."""
    return round(float(rng.uniform(*bounds)), 3)


def pick(rng: np.random.Generator, options) -> str:
    options = list(options)
    return options[int(rng.integers(len(options)))]


def choose_pan(rng: np.random.Generator) -> tuple[str, float, float]:
    extent = float(rng.uniform(*PAN_EXTENT))
    begin = float(rng.uniform(0.0, 1.0 - extent))
    ends = (round(begin, 3), round(begin + extent, 3))
    return ("pan",) + (ends if rng.integers(2) == 0 else ends[::-1])


def choose_static_crop(rng: np.random.Generator) -> tuple[str, float, float]:
    if rng.integers(2) == 0:
        return ("centre", CENTRE, CENTRE)
    x = draw_float(rng, OFF_CENTRE_RANGES[int(rng.integers(len(OFF_CENTRE_RANGES)))])
    return ("off_centre", x, x)


def choose_text(edit: Edit, rng: np.random.Generator) -> Edit:
    """R7: caption on one edge, watermark in a corner of the other, mild grade."""
    edge = pick(rng, EDGES)
    other = EDGES[1 - EDGES.index(edge)]
    mild = tuple(draw_float(rng, b) for b in (MILD_BRIGHTNESS, MILD_CONTRAST, MILD_SATURATION))
    return replace(edit, caption=(pick(rng, CAPTIONS), edge),
                   watermark=(pick(rng, HANDLES), f"{other}_{pick(rng, SIDES)}"), mild_eq=mild)


def choose_edit(recipe: str, audio: str, rng: np.random.Generator) -> Edit:
    """Every picture and sound choice of one clip except the music excerpt."""
    edit = Edit(crf=draw_int(rng, CRF_RANGE))
    if recipe == "R1":
        return replace(edit, crop=choose_pan(rng))
    if recipe in ("R2", "R8"):
        return replace(edit, crop=choose_static_crop(rng))
    if recipe == "R3":
        return replace(edit, crop=choose_static_crop(rng), light_filter=pick(rng, LIGHT_FILTERS))
    if recipe == "R4":
        return replace(edit, blur_sigma=draw_int(rng, BLUR_SIGMA))
    if recipe == "R5":
        return replace(edit, grade=pick(rng, GRADES))
    if recipe == rp.SPEED_RECIPE:
        kept = bool(rng.integers(2) == 0) if audio == rp.ORIGINAL else None
        return replace(edit, pitch_kept=kept)
    if recipe == "R7":
        return choose_text(edit, rng)
    raise ValueError(f"unknown recipe {recipe!r}")


# ---------------------------------------------------------------------------
# Music
# ---------------------------------------------------------------------------


def music_regions(ends: dict[str, float],
                  negative_spans: list[tuple[str, float, float]]) -> dict[str, list[Span]]:
    """Per music film: where excerpts may come from, MUSIC_MARGIN_S from every negative clip."""
    regions = {film: [(MUSIC_OPENING_S, ends[film])] for film in MUSIC_FILMS}
    for film, start, end in negative_spans:
        if film in regions:
            regions[film] = rp.subtract_span(
                regions[film], (start - MUSIC_MARGIN_S, end + MUSIC_MARGIN_S))
    return regions


def music_ok(level: Level) -> bool:
    return level.silences == 0 and level.rms_dbfs >= MIN_MUSIC_RMS_DBFS


def choose_music(rng: np.random.Generator, own_film: str, length_s: float,
                 regions: dict[str, list[Span]],
                 measure: Callable[[str, float, float], Level]) -> Music:
    """A seeded excerpt that passes the music check, never from the clip's own film."""
    films = [film for film in MUSIC_FILMS if film != own_film]
    for _ in range(MUSIC_TRIES):
        film = pick(rng, films)
        try:
            start = rp.place(rng, regions[film], length_s)
        except rp.PlanError:
            continue
        level = measure(film, start, length_s)
        if music_ok(level):
            return Music(film, start, length_s, round(level.rms_dbfs, 1),
                         round(level.peak_dbfs, 1))
    raise rp.PlanError(f"no {length_s:g} s music excerpt passed the check in {MUSIC_TRIES} tries")


def parse_level(stderr: str) -> Level:
    """silencedetect + astats output -> Level (the last, overall, astats values)."""
    rms = re.findall(r"RMS level dB: (\S+)", stderr)
    peak = re.findall(r"Peak level dB: (\S+)", stderr)
    if not rms or not peak:
        raise RuntimeError("ffmpeg printed no audio statistics")
    return Level(float(rms[-1]), float(peak[-1]), stderr.count("silence_start"))


def measure_excerpt(path: Path, start_s: float, length_s: float) -> Level:
    """Loudness and silences of path's first audio stream over one excerpt."""
    graph = (f"silencedetect=noise={SILENCE_NOISE_DB}dB:d={SILENCE_MIN_S:g},"
             "astats=measure_perchannel=none")
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-ss", f"{start_s:.3f}",
         "-t", f"{length_s:.3f}", "-i", str(path), "-map", "0:a:0", "-af", graph,
         "-f", "null", "-"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg could not measure {path.name}: {result.stderr.strip()}")
    return parse_level(result.stderr)


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


def even(value: float) -> int:
    """Nearest even pixel count (yuv420p needs even sizes)."""
    return max(2, 2 * round(value / 2))


def load_source(film: str) -> Source:
    path = raw_film_path(film)
    width, height = ck.source_sizes(path)[-1]
    return Source(path, (even(width), even(height)), rp.film_end_s(film, film_duration(path)))


def source_spans(plan: list[rp.PlanRow]) -> dict[tuple[str, str], float]:
    """(group, recipe) -> seconds of source film to cut."""
    return {(rp.GROUP_OF[p.film_id], p.recipe): p.source_span_s for p in plan}


def span_of(row: ck.Row, spans: dict[tuple[str, str], float]) -> float:
    return spans[(rp.GROUP_OF[row.film_id], row.recipe)]


def negative_spans(rows: list[ck.Row],
                   spans: dict[tuple[str, str], float]) -> list[tuple[str, float, float]]:
    """(film, start, end) of every clip whose film is not in the catalogue."""
    return [(r.film_id, r.true_start_s, r.true_start_s + span_of(r, spans))
            for r in rows if not r.in_catalogue]


def plan_jobs(rows: list[ck.Row], plan: list[rp.PlanRow], sources: dict[str, Source],
              seed: int, measure: Callable[[str, float, float], Level]) -> list[Job]:
    """Every clip's edit, in manifest order. Music excerpts never overlap each other."""
    spans = source_spans(plan)
    regions = music_regions({f: sources[f].end_s for f in MUSIC_FILMS},
                            negative_spans(rows, spans))
    jobs = []
    for row in rows:
        assert row.true_start_s is not None, f"{row.name}: no start"
        key = row.path.as_posix()
        edit = choose_edit(row.recipe, row.audio, clip_rng(key, seed, EDIT_STREAM))
        job = Job(row, sources[row.film_id], span_of(row, spans), edit)
        if row.audio == rp.REPLACED:
            music = choose_music(clip_rng(key, seed, MUSIC_STREAM), row.film_id, job.length_s,
                                 regions, measure)
            regions[music.film_id] = rp.subtract_span(
                regions[music.film_id], (music.start_s, music.start_s + music.length_s))
            job = replace(job, edit=replace(edit, music=music),
                          music_path=sources[music.film_id].path)
        jobs.append(job)
    return jobs


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------


def notes_text(edit: Edit, seed: int) -> str:
    """This script's part of `notes`: every chosen parameter, in a fixed order."""
    parts = [f"seed={seed}", f"crf={edit.crf}"]
    if edit.crop:
        mode, x_from, x_to = edit.crop
        where = f"{x_from:.3f}" if x_from == x_to else f"{x_from:.3f}->{x_to:.3f}"
        parts.append(f"crop={mode} x={where}")
    if edit.light_filter:
        parts.append(f"filter={edit.light_filter}")
    if edit.blur_sigma is not None:
        parts.append(f"blur_sigma={edit.blur_sigma}")
    if edit.grade:
        parts.append(f"grade={edit.grade}")
    if edit.pitch_kept is not None:
        parts.append(f"pitch={'kept' if edit.pitch_kept else 'not_kept'}")
    if edit.caption:
        parts.append(f"caption={edit.caption[0]} ({edit.caption[1]})")
    if edit.watermark:
        parts.append(f"watermark={edit.watermark[0]} ({edit.watermark[1]})")
    if edit.mild_eq:
        parts.append("mild_eq=brightness {:.3f} contrast {:.3f} saturation {:.3f}"
                     .format(*edit.mild_eq))
    if edit.music:
        m = edit.music
        parts.append(f"music={m.film_id} {m.start_s:.3f}+{m.length_s:.3f}s "
                     f"rms={m.rms_dbfs:.1f}dBFS peak={m.peak_dbfs:.1f}dBFS")
    return f"{GENERATOR}: " + PARAM_JOIN.join(parts)


def merged_notes(old: str, generated: str) -> str:
    """old with its generator part (if any) replaced by generated; a hand note is kept."""
    kept = "" if old.startswith(f"{GENERATOR}:") else old.split(f"{NOTES_JOIN}{GENERATOR}:")[0]
    return f"{kept}{NOTES_JOIN}{generated}" if kept else generated


def parse_records(text: str) -> list[dict[str, str]]:
    """Manifest text -> one dict per row, every column as written."""
    reader = csv.DictReader(io.StringIO(text, newline=""))
    assert tuple(reader.fieldnames or ()) == ck.REALWORLD_COLUMNS, reader.fieldnames
    return list(reader)


def updated_manifest(text: str, notes: dict[str, str]) -> str:
    """The manifest text with only the notes column changed (path -> generated notes)."""
    terminator = "\r\n" if "\r\n" in text else "\n"
    records = parse_records(text)
    assert {r["path"] for r in records} == notes.keys(), "manifest rows changed under us"
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=ck.REALWORLD_COLUMNS, lineterminator=terminator)
    writer.writeheader()
    for record in records:
        writer.writerow(record | {"notes": merged_notes(record["notes"], notes[record["path"]])})
    return out.getvalue()


def write_notes(path: Path, jobs: list[Job], seed: int) -> bool:
    """Write every job's notes; True when the file changed."""
    with path.open(newline="") as fh:
        text = fh.read()
    new = updated_manifest(text, {j.row.path.as_posix(): notes_text(j.edit, seed) for j in jobs})
    if new == text:
        return False
    part = path.with_name(f".{path.name}.part")
    with part.open("w", newline="") as fh:
        fh.write(new)
    os.replace(part, path)
    return True


# ---------------------------------------------------------------------------
# Filter graphs (pure: strings only)
# ---------------------------------------------------------------------------


def landscape_frame(size: Size) -> tuple[list[str], Size]:
    """Filters and output size: the source's size, or fitted and padded into 1920x1080."""
    width, height = size
    max_w, max_h = LANDSCAPE_MAX
    if width <= max_w and height <= max_h:
        return [], (width, height)
    scale = min(max_w / width, max_h / height)
    return ([f"scale={even(width * scale)}:{even(height * scale)}",
             f"pad={max_w}:{max_h}:(ow-iw)/2:(oh-ih)/2"], LANDSCAPE_MAX)


def output_size(recipe: str, source_size: Size) -> Size:
    if rp.RECIPES[recipe].orientation == rp.PORTRAIT:
        return PORTRAIT_SIZE
    return landscape_frame(source_size)[1]


def crop_width(height: int) -> int:
    return even(height * CROP_RATIO[0] / CROP_RATIO[1])


def crop_filter(size: Size, crop: tuple[str, float, float], length_s: float) -> str:
    """9:16 crop; x moves linearly from x_from to x_to over the clip when they differ."""
    width, height = size
    crop_w = crop_width(height)
    free = width - crop_w
    assert free >= 0, f"{size} is narrower than 9:16"
    x_from, x_to = round(free * crop[1]), round(free * crop[2])
    if x_from == x_to:
        return f"crop={crop_w}:{height}:{x_from}:0"
    return (f"crop={crop_w}:{height}:x='{x_from}+({x_to - x_from})*clip(t/{length_s:g},0,1)'"
            ":y=0")


def exact_cut(job: Job, audio: bool = False) -> str:
    """Keep [start, start + span] of the source by timestamp, then restart time at 0."""
    start, end = job.pre_roll_s, job.pre_roll_s + job.span_s
    prefix = "a" if audio else ""
    return f"{prefix}trim=start={start:.3f}:end={end:.3f},{prefix}setpts=PTS-STARTPTS"


def square_pixels(size: Size) -> str:
    return f"scale={size[0]}:{size[1]},setsar=1"


def finish() -> str:
    return f"fps={rp.EXPORT_FPS},format={PIXEL_FORMAT}"


def portrait_chain(job: Job) -> list[str]:
    """R1, R2, R3, R8: 9:16 crop scaled to the portrait frame, light filter if any."""
    width, height = PORTRAIT_SIZE
    chain = [exact_cut(job), square_pixels(job.source.size),
             crop_filter(job.source.size, job.edit.crop, job.length_s),
             f"scale={width}:{height},setsar=1"]
    return chain + ([LIGHT_FILTERS[job.edit.light_filter]] if job.edit.light_filter not in
                    (None, "none") else [])


def blurred_frame_graph(job: Job) -> str:
    """R4: the whole picture at full width over a blurred copy that fills the frame."""
    width, height = PORTRAIT_SIZE
    return (f"[0:v]{exact_cut(job)},{square_pixels(job.source.size)},split=2[back][front];"
            f"[back]scale={width}:{height}:force_original_aspect_ratio=increase:"
            "force_divisible_by=2,"
            f"crop={width}:{height},gblur=sigma={job.edit.blur_sigma}[blurred];"
            f"[front]scale={width}:-2[fitted];"
            f"[blurred][fitted]overlay=(W-w)/2:(H-h)/2,{finish()}[v]")


def landscape_chain(job: Job) -> list[str]:
    """R5, R6, R7 before any overlay: square pixels, frame, grade or speed."""
    chain = [exact_cut(job), square_pixels(job.source.size)] + landscape_frame(job.source.size)[0]
    edit = job.edit
    if edit.grade:
        chain.append(GRADES[edit.grade])
    if job.row.recipe == rp.SPEED_RECIPE:
        chain.append(f"setpts=PTS/{job.row.speed:g}")
    if edit.mild_eq:
        chain.append("eq=brightness={:g}:contrast={:g}:saturation={:g}".format(*edit.mild_eq))
    return chain


def video_graph(job: Job) -> str:
    """The filter_complex part that ends in [v]. R7 overlays input 1 (the text PNG)."""
    if job.row.recipe == "R4":
        return blurred_frame_graph(job)
    if rp.RECIPES[job.row.recipe].orientation == rp.PORTRAIT:
        return f"[0:v]{','.join(portrait_chain(job))},{finish()}[v]"
    if job.edit.caption:
        return f"[0:v]{','.join(landscape_chain(job))}[base];[base][1:v]overlay=0:0,{finish()}[v]"
    return f"[0:v]{','.join(landscape_chain(job))},{finish()}[v]"


def speed_audio(speed: float, pitch_kept: bool) -> str:
    """R6: atempo keeps the pitch; asetrate plays the samples faster, like tape."""
    if pitch_kept:
        return f"atempo={speed:g}"
    return (f"aresample={AUDIO_RATE_HZ},asetrate={round(AUDIO_RATE_HZ * speed)},"
            f"aresample={AUDIO_RATE_HZ}")


def audio_graph(job: Job) -> str:
    """The filter_complex part that ends in [a]; empty unless the film's sound is kept."""
    if job.row.audio != rp.ORIGINAL:
        return ""
    chain = [exact_cut(job, audio=True)]
    if job.row.recipe == rp.SPEED_RECIPE:
        chain.append(speed_audio(job.row.speed, job.edit.pitch_kept))
    return f"[0:a:0]{','.join(chain)}[a]"


def audio_args(job: Job, music_input: int) -> list[str]:
    """How the clip gets its sound: the film's, filtered, music, or none."""
    if job.row.audio in (rp.MUTED, rp.NO_AUDIO):
        return ["-an"]
    mapped = f"{music_input}:a:0" if job.row.audio == rp.REPLACED else "[a]"
    return ["-map", mapped, "-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(AUDIO_RATE_HZ),
            "-ac", str(AUDIO_CHANNELS)]


def ffmpeg_command(job: Job, out: Path, overlay: Path | None = None) -> list[str]:
    """One ffmpeg run: early seek, exact `trim`, the recipe's graph, H.264 + AAC MP4."""
    row = job.row
    command = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
               "-ss", f"{row.true_start_s - job.pre_roll_s:.3f}",
               "-t", f"{job.pre_roll_s + job.span_s + READ_SLACK_S:.3f}",
               "-i", str(job.source.path)]
    if overlay is not None:
        command += ["-i", str(overlay)]
    music_input = 1 + (overlay is not None)
    if job.edit.music:
        music = job.edit.music
        command += ["-ss", f"{music.start_s:.3f}", "-t", f"{music.length_s:.3f}",
                    "-i", str(job.music_path)]
    graph = ";".join(part for part in (video_graph(job), audio_graph(job)) if part)
    command += ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264",
                "-preset", X264_PRESET, "-crf", str(job.edit.crf), "-pix_fmt", PIXEL_FORMAT]
    return command + audio_args(job, music_input) + ["-movflags", "+faststart", str(out)]


# ---------------------------------------------------------------------------
# Text overlay (R7): this ffmpeg has no drawtext, so OpenCV draws a PNG
# ---------------------------------------------------------------------------


def _fitted_scale(text: str, thickness: int, letter_px: float, max_width_px: float) -> float:
    (width, height), _ = cv2.getTextSize(text, TEXT_FONT, 1.0, thickness)
    return min(letter_px / height, max_width_px / width)


def _draw_text(image: np.ndarray, text: str, place: str, letter_share: float,
               width_share: float, alpha: int) -> None:
    """White text with a dark outline at place ('top', 'bottom', 'top_left', ...)."""
    height, width = image.shape[:2]
    thickness = max(1, round(height * letter_share / 12))
    scale = _fitted_scale(text, thickness, height * letter_share, width * width_share)
    (text_w, text_h), baseline = cv2.getTextSize(text, TEXT_FONT, scale, thickness)
    margin = round(height * TEXT_MARGIN)
    x = {"left": margin, "right": width - margin - text_w}.get(place.split("_")[-1],
                                                               (width - text_w) // 2)
    y = margin + text_h if place.startswith("top") else height - margin - baseline
    for colour, extra in (((0, 0, 0, alpha), 2 * thickness), ((255, 255, 255, alpha), 0)):
        cv2.putText(image, text, (x, y), TEXT_FONT, scale, colour, thickness + extra, cv2.LINE_AA)


def text_overlay(size: Size, edit: Edit) -> np.ndarray:
    """A transparent BGRA picture of the clip's size with the caption and the watermark."""
    image = np.zeros((size[1], size[0], 4), np.uint8)
    _draw_text(image, edit.caption[0], edit.caption[1], CAPTION_HEIGHT, CAPTION_MAX_WIDTH, OPAQUE)
    _draw_text(image, edit.watermark[0], edit.watermark[1], WATERMARK_HEIGHT,
               WATERMARK_MAX_WIDTH, WATERMARK_ALPHA)
    return image


# ---------------------------------------------------------------------------
# Making the clips
# ---------------------------------------------------------------------------


def assert_outside_raw(path: Path) -> None:
    raw = RAW_DIR.resolve()
    assert raw != path.resolve() and raw not in path.resolve().parents, \
        f"{path}: never write into {RAW_DIR}"


def make_clip(job: Job, temp_dir: Path) -> None:
    """Write job's clip via a hidden part file, so a failed run leaves no clip behind."""
    out = job.row.path
    assert_outside_raw(out)
    overlay = None
    if job.edit.caption:
        overlay = temp_dir / f"{out.stem}_text.png"
        size = output_size(job.row.recipe, job.source.size)
        assert cv2.imwrite(str(overlay), text_overlay(size, job.edit)), overlay
    part = out.with_name(f".{out.stem}.part.mp4")
    result = subprocess.run(ffmpeg_command(job, part, overlay), capture_output=True, text=True)
    if result.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed on {out.name}: {result.stderr.strip()}")
    os.replace(part, out)


def set_bytes(clips_dir: Path) -> int:
    return sum(p.stat().st_size for p in clips_dir.glob("*.mp4"))


def make_all(jobs: list[Job], clips_dir: Path, rebuild: bool) -> list[str]:
    """Make each missing clip (each clip with --rebuild); one table row per clip."""
    lines = []
    with tempfile.TemporaryDirectory() as temp:
        for n, job in enumerate(jobs, 1):
            out = job.row.path
            status = "skipped"
            if rebuild or not out.exists():
                print(f"  [{n}/{len(jobs)}] {out.name} ...", file=sys.stderr)
                make_clip(job, Path(temp))
                status = "made"
            lines.append(f"{out.name},{job.row.recipe},{status},"
                         f"{out.stat().st_size / BYTES_PER_MB:.1f}")
            if set_bytes(clips_dir) > MAX_SET_BYTES:
                limit_mb = MAX_SET_BYTES // BYTES_PER_MB
                raise RuntimeError(f"{clips_dir} passed {limit_mb} MB; stopped")
    return lines


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def checked_rows(manifest: Path, plan: list[rp.PlanRow], clips_dir: Path) -> list[ck.Row]:
    """The manifest rows, refused unless they match the plan and live in clips_dir."""
    rows = ck.load_realworld_manifest(manifest)
    errors = ck.unknown_errors(rows) or ck.plan_errors(rows, plan)
    errors += [f"{r.path}: not in {clips_dir}" for r in rows
               if r.path.resolve().parent != clips_dir.resolve()]
    errors += [f"{r.name}: true_start_seconds is blank" for r in rows if r.true_start_s is None]
    if errors:
        raise ValueError("; ".join(errors))
    return rows


def print_error(message: str, fix: str) -> int:
    print(f"error: {message}\nhelp[1]:\n  {fix}")
    return 1


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Make the real-world clips by script.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--rebuild", action="store_true", help="make existing clips again")
    parser.add_argument("--manifest", type=Path, default=ck.MANIFEST_PATH)
    parser.add_argument("--plan", type=Path, default=rp.PLAN_PATH)
    parser.add_argument("--clips", type=Path, default=ck.CLIPS_DIR)
    parser.add_argument("--checksums", type=Path, default=ck.CHECKSUMS_PATH)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.checksums.exists():
        return print_error(f"{args.checksums} exists: the set is frozen",
                           "Frozen clips are never re-cut; drop a broken clip and report it")
    try:
        plan = rp.load_plan(args.plan)
        rows = checked_rows(args.manifest, plan, args.clips)
        sources = {f: load_source(f) for f in sorted({r.film_id for r in rows} | set(MUSIC_FILMS))}
        print("  choosing parameters and checking music ...", file=sys.stderr)
        def measure(film: str, start: float, length: float) -> Level:
            return measure_excerpt(sources[film].path, start, length)

        jobs = plan_jobs(rows, plan, sources, args.seed, measure)
        notes_changed = write_notes(args.manifest, jobs, args.seed)
        args.clips.mkdir(parents=True, exist_ok=True)
        table = make_all(jobs, args.clips, args.rebuild)
    except (OSError, ValueError, AssertionError, RuntimeError, rp.PlanError) as exc:
        return print_error(str(exc), "Fix the cause, then run this again (made clips are kept)")
    made = sum(line.split(",")[2] == "made" for line in table)
    print("\n".join([f"make: {args.clips} seed={args.seed}",
                     f"notes: {'written' if notes_changed else 'unchanged'} ({len(jobs)} rows)"]
                    + rp.table("clips", "name,recipe,status,mb", table)
                    + [f"made: {made}", f"skipped: {len(table) - made}",
                       f"set_mb: {set_bytes(args.clips) / BYTES_PER_MB:.1f} "
                       f"(limit {MAX_SET_BYTES // BYTES_PER_MB})",
                       "help[2]:",
                       "  Run `.venv/bin/python scripts/check_realworld_set.py` to check the set",
                       "  Run `.venv/bin/python scripts/preview_realworld_set.py` for a preview"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
