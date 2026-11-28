"""Distortion generator for query clips.

Each function in this module takes a clean clip and writes a distorted version.
plan_distortions builds all eight distortions for one clip as DistortionPlan
objects — the caller decides which ones to execute and can skip existing files
for idempotency.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from sceneit import media
from sceneit.config import DEFAULT_SEED
from sceneit.ingest import CLIP_DURATION_SECONDS, VIDEO_ENCODE_CRF, VIDEO_ENCODE_PRESET

# 1.25× speed is a common social-media distortion; covers both pitch-preserving
# (setpts + atempo) and raw tape-speed (setpts + asetrate/aresample) variants.
SPEED_FACTOR = 1.25

# Colour-grade parameters.  Named constants so they appear in experiments.md
# when results are reported against them.
GRADE_BRIGHTNESS = 0.05   # slight lift
GRADE_CONTRAST = 1.10     # slightly punchy
GRADE_SATURATION = 1.20   # slightly vivid
GRADE_HUE_DEGREES = 10.0  # 10° hue rotation

# Minimum pixel distance from the centred crop offset for the off-centre crop
# variant. 50 px is ~2.6 % of a 1920-wide source — clearly off-centre but
# achievable on every real film. If the source is too narrow to allow this
# margin, the offset falls back to unconstrained random (logged to stderr).
CROP_OFFCENTRE_MIN_PX = 50


# ---------------------------------------------------------------------------
# Crop helpers (pure)
# ---------------------------------------------------------------------------


def crop_width_for_height(height: int) -> int:
    """Return the 9:16 crop width for a given height, rounded down to even."""
    w = int(height * 9 / 16)
    return w - (w % 2)  # even width required by most H.264 encoders


def centred_offset(source_w: int, crop_w: int) -> int:
    """X offset that centres a crop_w-wide crop within source_w pixels."""
    return max(0, (source_w - crop_w) // 2)


def random_offset(source_w: int, crop_w: int, rng: np.random.Generator) -> int:
    """Uniformly random X offset for a crop_w-wide crop within source_w pixels."""
    max_x = source_w - crop_w
    if max_x <= 0:
        return 0
    return int(rng.integers(0, max_x + 1))


def offcentre_offset(source_w: int, crop_w: int, rng: np.random.Generator) -> int:
    """Random X offset at least CROP_OFFCENTRE_MIN_PX px from the centred offset.

    Picks uniformly from [0, cx−MIN] ∪ [cx+MIN, max_x].  Falls back to
    unconstrained random_offset with a stderr warning if the frame is too
    narrow to satisfy the constraint.
    """
    max_x = source_w - crop_w
    if max_x <= 0:
        return 0
    cx = centred_offset(source_w, crop_w)
    left_end = cx - CROP_OFFCENTRE_MIN_PX      # inclusive upper bound of left range
    right_start = cx + CROP_OFFCENTRE_MIN_PX   # inclusive lower bound of right range
    left_size = max(0, left_end + 1)            # count of valid offsets in [0, left_end]
    right_size = max(0, max_x - right_start + 1)  # count in [right_start, max_x]
    total = left_size + right_size
    if total <= 0:
        print(
            f"warning: source width {source_w} too narrow for "
            f"{CROP_OFFCENTRE_MIN_PX}px off-centre crop; using unconstrained offset",
            file=sys.stderr,
        )
        return int(rng.integers(0, max_x + 1))
    idx = int(rng.integers(0, total))
    return idx if idx < left_size else right_start + (idx - left_size)


# ---------------------------------------------------------------------------
# RNG factory
# ---------------------------------------------------------------------------


def clip_rng(
    clip_path: Path | str,
    seed: int = DEFAULT_SEED,
    distortion_type: str = "",
) -> np.random.Generator:
    """Return a deterministic RNG for one clip (and optionally one distortion type).

    Pass clip_path as the manifest-relative string (e.g.
    ``"data/distorted/film_30.0s_clean.mp4"``) so the hash is stable
    regardless of where the project lives.  Uses sha256; hash() is
    randomised across Python sessions.

    When distortion_type is given, the hash is derived from
    ``"{clip_path}:{distortion_type}"`` so each distortion gets an
    independent RNG stream.
    """
    combined = f"{clip_path}:{distortion_type}" if distortion_type else str(clip_path)
    h = int(hashlib.sha256(combined.encode()).hexdigest(), 16)
    h &= 0xFFFF_FFFF_FFFF_FFFF
    return np.random.default_rng(seed ^ h)


# ---------------------------------------------------------------------------
# ffprobe helpers
# ---------------------------------------------------------------------------


def _probe_video_size(path: Path | str) -> tuple[int, int]:
    """Return (width, height) of the first video stream."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    w, h = result.stdout.strip().split(",")
    return int(w), int(h)


def _probe_audio_rate(path: Path | str) -> int:
    """Return the sample rate Hz of the first audio stream."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "stream=sample_rate",
            "-of", "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr.strip()}")
    return int(result.stdout.strip())


# ---------------------------------------------------------------------------
# ffmpeg apply functions (private)
# ---------------------------------------------------------------------------


def _run_ffmpeg(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg failed: {result.stderr.decode(errors='replace')}"
        )


def _apply_crop(
    src: Path, out: Path, x: int, h: int, has_audio: bool
) -> None:
    """Crop to 9:16 at horizontal offset x; audio passes through unchanged."""
    crop_w = crop_width_for_height(h)
    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src),
        "-map", "v:0",
        "-vf", f"crop={crop_w}:{h}:{x}:0",
        "-c:v", "libx264", "-preset", VIDEO_ENCODE_PRESET, "-crf", VIDEO_ENCODE_CRF,
    ]
    if has_audio:
        command += ["-map", "a:0", "-c:a", "copy"]
    _run_ffmpeg(command + [str(out)])


def _apply_speed(
    src: Path,
    out: Path,
    preserve_pitch: bool,
    has_audio: bool,
    audio_rate: int | None = None,
) -> None:
    """Speed video and audio up by SPEED_FACTOR.

    preserve_pitch=True: audio tempo raised, pitch unchanged (atempo).
    preserve_pitch=False: pitch and tempo both raised (asetrate + aresample).
    """
    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src),
        "-map", "v:0",
        "-vf", f"setpts=PTS/{SPEED_FACTOR}",
        "-c:v", "libx264", "-preset", VIDEO_ENCODE_PRESET, "-crf", VIDEO_ENCODE_CRF,
    ]
    if has_audio:
        if preserve_pitch:
            af = f"atempo={SPEED_FACTOR}"
        else:
            assert audio_rate is not None, "audio_rate required for speed125"
            new_rate = int(audio_rate * SPEED_FACTOR)
            af = f"asetrate={new_rate},aresample={audio_rate}"
        command += ["-map", "a:0", "-af", af, "-c:a", "aac"]
    _run_ffmpeg(command + [str(out)])


def _apply_grade(src: Path, out: Path, has_audio: bool) -> None:
    """Colour grade: eq filter + hue shift; audio passes through unchanged."""
    vf = (
        f"eq=brightness={GRADE_BRIGHTNESS}"
        f":contrast={GRADE_CONTRAST}"
        f":saturation={GRADE_SATURATION}"
        f",hue=h={GRADE_HUE_DEGREES}"
    )
    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src),
        "-map", "v:0",
        "-vf", vf,
        "-c:v", "libx264", "-preset", VIDEO_ENCODE_PRESET, "-crf", VIDEO_ENCODE_CRF,
    ]
    if has_audio:
        command += ["-map", "a:0", "-c:a", "copy"]
    _run_ffmpeg(command + [str(out)])


def _apply_resound(
    src: Path,
    out: Path,
    track: Path,
    track_start: float,
    clip_duration: float,
) -> None:
    """Replace audio with clip_duration seconds of track starting at track_start.

    Works on no-audio sources (the_immigrant): 0:v:0 supplies video,
    1:a:0 supplies the replacement track, so the output gains audio.
    """
    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src),
        "-ss", str(track_start), "-i", str(track),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-t", str(clip_duration),
        "-c:v", "copy",
        "-c:a", "aac",
    ]
    _run_ffmpeg(command + [str(out)])


# ---------------------------------------------------------------------------
# Track selection
# ---------------------------------------------------------------------------


def _select_track(
    rng: np.random.Generator,
    track_durations: dict[Path, float],
    clip_duration: float,
) -> tuple[Path, float]:
    """Pick a track and start point using rng.

    Warns on stderr about tracks that are too short to skip; raises
    RuntimeError if none are long enough.
    """
    suitable: list[tuple[Path, float]] = []
    for track, dur in sorted(track_durations.items()):  # sorted for determinism
        if dur < clip_duration:
            print(
                f"warning: {track.name!r} is {dur:.1f}s < {clip_duration:.1f}s, skipping",
                file=sys.stderr,
            )
        else:
            suitable.append((track, dur))
    if not suitable:
        raise RuntimeError(
            f"No audio track is at least {clip_duration:.1f}s long; "
            "cannot apply resound distortion"
        )
    idx = int(rng.integers(0, len(suitable)))
    track, dur = suitable[idx]
    max_start = dur - clip_duration
    start = float(rng.uniform(0.0, max_start))
    return track, start


# ---------------------------------------------------------------------------
# Distortion plan
# ---------------------------------------------------------------------------


@dataclass
class DistortionPlan:
    """One distortion to apply to one source clip."""

    out_path: Path
    distortion_type: str
    apply_fn: Callable[[], None] = field(repr=False)


def plan_distortions(
    clean_row: dict,
    seed: int,
    track_durations: dict[Path, float],
) -> list[DistortionPlan]:
    """Return all eight DistortionPlans for one clean clip.

    Each distortion type that uses random draws gets its own independent RNG
    derived from clip_rng(path_str, seed, distortion_type), where path_str is
    the manifest-relative path string from clean_row["path"].  This means
    random draws are independent across distortion types and stable regardless
    of the order in which distortions are planned or applied.

    Callers check (film_id, true_start_seconds, distortion_type) against the
    existing manifest to skip; they call plan.apply_fn() only for new clips.
    """
    path_str = clean_row["path"]  # manifest-relative string — never resolve to absolute
    src = Path(path_str)
    out_dir = src.parent
    # Strip _clean suffix to build sibling names.
    stem = src.stem.removesuffix("_clean")

    w, h = _probe_video_size(src)
    has_audio = media.has_audio(src)
    audio_rate = _probe_audio_rate(src) if has_audio else None
    crop_w = min(crop_width_for_height(h), w)  # never exceed source width

    # --- independent RNG per distortion type ---
    rng_crop = clip_rng(path_str, seed, "crop916o")
    rng_resound = clip_rng(path_str, seed, "resound")
    rng_stacked = clip_rng(path_str, seed, "crop916o+grade+resound")

    offset_single = offcentre_offset(w, crop_w, rng_crop)
    track_single, track_start_single = _select_track(rng_resound, track_durations, CLIP_DURATION_SECONDS)
    offset_stacked = offcentre_offset(w, crop_w, rng_stacked)
    track_stacked, track_start_stacked = _select_track(rng_stacked, track_durations, CLIP_DURATION_SECONDS)

    cx = centred_offset(w, crop_w)
    track_single_stem = track_single.stem.replace(" ", "_")
    track_stacked_stem = track_stacked.stem.replace(" ", "_")

    plans: list[DistortionPlan] = []

    # 1. crop916c
    out = out_dir / f"{stem}_crop916c.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="crop916c",
        apply_fn=lambda o=out: _apply_crop(src, o, cx, h, has_audio),
    ))

    # 2. crop916o
    out = out_dir / f"{stem}_crop916o_x{offset_single}.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="crop916o",
        apply_fn=lambda o=out, x=offset_single: _apply_crop(src, o, x, h, has_audio),
    ))

    # 3. speed125p
    out = out_dir / f"{stem}_speed125p.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="speed125p",
        apply_fn=lambda o=out: _apply_speed(src, o, True, has_audio, audio_rate),
    ))

    # 4. speed125
    out = out_dir / f"{stem}_speed125.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="speed125",
        apply_fn=lambda o=out: _apply_speed(src, o, False, has_audio, audio_rate),
    ))

    # 5. grade
    out = out_dir / f"{stem}_grade.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="grade",
        apply_fn=lambda o=out: _apply_grade(src, o, has_audio),
    ))

    # 6. resound
    out = out_dir / f"{stem}_resound_{track_single_stem}.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="resound",
        apply_fn=lambda o=out, t=track_single, ts=track_start_single:
            _apply_resound(src, o, t, ts, CLIP_DURATION_SECONDS),
    ))

    # 7. crop916c + speed125p
    out = out_dir / f"{stem}_crop916c+speed125p.mp4"
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="crop916c+speed125p",
        apply_fn=lambda o=out: _stack_crop_speed(src, o, cx, h, has_audio, audio_rate),
    ))

    # 8. crop916o + grade + resound
    out = out_dir / (
        f"{stem}_crop916o+grade+resound"
        f"_x{offset_stacked}_{track_stacked_stem}.mp4"
    )
    plans.append(DistortionPlan(
        out_path=out,
        distortion_type="crop916o+grade+resound",
        apply_fn=lambda o=out, x=offset_stacked, t=track_stacked, ts=track_start_stacked:
            _stack_crop_grade_resound(src, o, x, h, has_audio, t, ts),
    ))

    return plans


# ---------------------------------------------------------------------------
# Stacked helpers
# ---------------------------------------------------------------------------


def _stack_crop_speed(
    src: Path,
    out: Path,
    x: int,
    h: int,
    has_audio: bool,
    audio_rate: int | None,
) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir) / "crop.mp4"
        _apply_crop(src, tmp, x, h, has_audio)
        _apply_speed(tmp, out, preserve_pitch=True, has_audio=has_audio,
                     audio_rate=audio_rate)


def _stack_crop_grade_resound(
    src: Path,
    out: Path,
    x: int,
    h: int,
    has_audio: bool,
    track: Path,
    track_start: float,
) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_crop = Path(tmpdir) / "crop.mp4"
        tmp_grade = Path(tmpdir) / "grade.mp4"
        _apply_crop(src, tmp_crop, x, h, has_audio)
        _apply_grade(tmp_crop, tmp_grade, has_audio)
        _apply_resound(tmp_grade, out, track, track_start, CLIP_DURATION_SECONDS)
