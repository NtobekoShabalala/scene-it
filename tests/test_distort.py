"""Distortion generator tests: pure functions and ffmpeg-backed clip checks."""

from __future__ import annotations

import shutil
import subprocess

import numpy as np
import pytest

from sceneit import synthetic
from sceneit.config import DEFAULT_SEED
from sceneit.distort import (
    _select_track,
    centred_offset,
    clip_rng,
    crop_width_for_height,
    offcentre_offset,
    plan_distortions,
    random_offset,
)
from sceneit.ingest import CLIP_DURATION_SECONDS as INGEST_CLIP_DURATION

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
_SKIP_FFMPEG = pytest.mark.skipif(
    _FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed"
)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def tiny_film(tmp_path):
    """A 15 s synthetic film (long enough for plan_distortions to probe)."""
    return synthetic.build_film(0, tmp_path / "film.mp4", seconds=15.0, seed=DEFAULT_SEED)


@pytest.fixture
def clean_clip(tiny_film, tmp_path):
    """A 10 s clean clip cut from tiny_film; named with the _clean suffix."""
    out = tmp_path / "big_buck_bunny_30.0s_clean.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(tiny_film),
            "-t", "10",
            "-map", "v:0", "-map", "a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-c:a", "aac",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    return out


@pytest.fixture
def audio_track(tmp_path):
    """A 30 s synthetic audio track (sine wave at 440 Hz)."""
    track = tmp_path / "test_track.mp3"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi",
            "-i", "sine=frequency=440:duration=30",
            str(track),
        ],
        check=True,
        capture_output=True,
    )
    return track


# ---------------------------------------------------------------------------
# Pure tests — no ffmpeg
# ---------------------------------------------------------------------------


def test_crop_width_for_height_is_9_16():
    # 1080 → 607.5 → 607 → 606 (even)
    assert crop_width_for_height(1080) == 606
    # 720 → 405 → 404 (even)
    assert crop_width_for_height(720) == 404
    # Result is always even
    for h in range(36, 1081, 10):
        w = crop_width_for_height(h)
        assert w % 2 == 0, f"crop_width_for_height({h}) = {w} is not even"


def test_centred_offset_centres():
    # 1920 wide source, 606 crop → offset centres it
    off = centred_offset(1920, 606)
    assert off == (1920 - 606) // 2


def test_centred_offset_zero_when_no_room():
    assert centred_offset(100, 100) == 0
    assert centred_offset(100, 200) == 0  # crop wider than source → clamp


def test_random_offset_in_range():
    rng = np.random.default_rng(42)
    for _ in range(50):
        off = random_offset(1920, 606, rng)
        assert 0 <= off <= 1920 - 606


def test_random_offset_zero_when_no_room():
    rng = np.random.default_rng(42)
    assert random_offset(606, 606, rng) == 0
    assert random_offset(500, 606, rng) == 0  # crop wider than source


def test_select_track_rejects_short_tracks(tmp_path):
    # Tracks shorter than clip_duration must be warned and skipped.
    short = tmp_path / "short.mp3"
    long = tmp_path / "long.mp3"
    rng = np.random.default_rng(1)
    track_durations = {short: 5.0, long: 30.0}
    track, start = _select_track(rng, track_durations, clip_duration=10.0)
    assert track == long
    assert 0.0 <= start <= 30.0 - 10.0


def test_select_track_raises_when_all_too_short(tmp_path):
    rng = np.random.default_rng(1)
    track_durations = {tmp_path / "t.mp3": 5.0}
    with pytest.raises(RuntimeError, match="No audio track"):
        _select_track(rng, track_durations, clip_duration=10.0)


def test_clip_rng_stable_for_same_string():
    """Same relative path string and seed → identical first draw."""
    r1 = clip_rng("data/distorted/foo_clean.mp4", 42)
    r2 = clip_rng("data/distorted/foo_clean.mp4", 42)
    assert r1.integers(10**9) == r2.integers(10**9)


def test_clip_rng_differs_for_absolute_vs_relative():
    """Absolute path → different hash than relative path; must not be confused."""
    r1 = clip_rng("data/distorted/foo_clean.mp4", 42)
    r2 = clip_rng("/abs/path/data/distorted/foo_clean.mp4", 42)
    assert r1.integers(10**9) != r2.integers(10**9)


@_SKIP_FFMPEG
def test_plan_distortions_stable_paths(clean_clip, audio_track):
    """Same inputs → identical plan output paths on two separate calls."""
    track_durations = {audio_track: 30.0}
    clean_row = {"path": str(clean_clip)}

    plans1 = plan_distortions(clean_row, DEFAULT_SEED, track_durations)
    plans2 = plan_distortions(clean_row, DEFAULT_SEED, track_durations)

    assert [str(p.out_path) for p in plans1] == [str(p.out_path) for p in plans2]
    assert [p.distortion_type for p in plans1] == [p.distortion_type for p in plans2]


@_SKIP_FFMPEG
def test_plan_distortions_returns_eight(clean_clip, audio_track):
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(clean_clip)}, DEFAULT_SEED, track_durations)
    assert len(plans) == 8


# ---------------------------------------------------------------------------
# ffmpeg-backed clip checks
# ---------------------------------------------------------------------------


def _probe_dimensions(path) -> tuple[int, int]:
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
        check=True,
    )
    w, h = result.stdout.strip().split(",")
    return int(w), int(h)


def _probe_clip_duration(path) -> float:
    import json
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(json.loads(result.stdout)["format"]["duration"])


def _has_audio_stream(path) -> bool:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip() != ""


def _decode_audio_samples(path, n_samples: int = 4000, seek_s: float = 0.0) -> np.ndarray:
    """Decode n_samples PCM samples from path at seek_s, as 16 kHz mono float32."""
    cmd = ["ffmpeg", "-loglevel", "error"]
    if seek_s > 0:
        cmd += ["-ss", str(seek_s)]
    cmd += ["-i", str(path), "-f", "f32le", "-ac", "1", "-ar", "16000", "pipe:1"]
    result = subprocess.run(cmd, capture_output=True, check=True)
    raw = result.stdout[:n_samples * 4]  # 4 bytes per float32 sample
    return np.frombuffer(raw, dtype=np.float32).copy()


@_SKIP_FFMPEG
def test_crop916c_dimensions(clean_clip, audio_track, tmp_path):
    """Centred 9:16 crop produces the expected width."""
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(clean_clip)}, DEFAULT_SEED, track_durations)
    crop_plan = next(p for p in plans if p.distortion_type == "crop916c")
    crop_plan.apply_fn()
    assert crop_plan.out_path.exists()
    w, h = _probe_dimensions(crop_plan.out_path)
    assert w % 2 == 0
    # Width must be ≤ height (portrait or square)
    assert w <= h


@_SKIP_FFMPEG
def test_speed125p_duration(clean_clip, audio_track, tmp_path):
    """Pitch-preserving speed-up produces a clip ~20% shorter."""
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(clean_clip)}, DEFAULT_SEED, track_durations)
    plan = next(p for p in plans if p.distortion_type == "speed125p")
    plan.apply_fn()
    assert plan.out_path.exists()
    dur = _probe_clip_duration(plan.out_path)
    expected = INGEST_CLIP_DURATION / 1.25
    assert dur == pytest.approx(expected, rel=0.05)


@_SKIP_FFMPEG
def test_speed125_duration(clean_clip, audio_track, tmp_path):
    """Pitch+tempo speed-up produces a clip ~20% shorter."""
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(clean_clip)}, DEFAULT_SEED, track_durations)
    plan = next(p for p in plans if p.distortion_type == "speed125")
    plan.apply_fn()
    assert plan.out_path.exists()
    dur = _probe_clip_duration(plan.out_path)
    expected = INGEST_CLIP_DURATION / 1.25
    assert dur == pytest.approx(expected, rel=0.05)


@_SKIP_FFMPEG
def test_resound_on_silent_source_adds_audio(tmp_path, audio_track):
    """resound adds an audio stream even when the source has none."""
    silent = tmp_path / "silent_clean.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi",
            "-i", "color=black:size=64x36:rate=5:duration=10",
            "-an",
            str(silent),
        ],
        check=True,
        capture_output=True,
    )
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(silent)}, DEFAULT_SEED, track_durations)
    plan = next(p for p in plans if p.distortion_type == "resound")
    plan.apply_fn()
    assert plan.out_path.exists()
    assert _has_audio_stream(plan.out_path), "expected audio stream in resound output"


@_SKIP_FFMPEG
def test_resound_replaces_original_audio(clean_clip, audio_track):
    """resound output audio matches the replacement track, not the original clip.

    The synthetic clip has a complex evolving tone (pitch-varying sine + chirp
    + noise).  The replacement track is a constant 440 Hz sine.  MSE between
    output and track must be lower than MSE between output and original.
    """
    track_durations = {audio_track: 30.0}
    plans = plan_distortions({"path": str(clean_clip)}, DEFAULT_SEED, track_durations)
    plan = next(p for p in plans if p.distortion_type == "resound")
    plan.apply_fn()
    assert plan.out_path.exists()

    # Re-derive the same track and start offset the plan used.
    rng = clip_rng(str(clean_clip), DEFAULT_SEED, "resound")
    track, start_s = _select_track(rng, track_durations, INGEST_CLIP_DURATION)

    out_audio = _decode_audio_samples(plan.out_path)
    track_audio = _decode_audio_samples(track, seek_s=start_s)
    orig_audio = _decode_audio_samples(clean_clip)

    n = min(len(out_audio), len(track_audio), len(orig_audio))
    assert n > 0, "no audio samples decoded"
    mse_track = float(np.mean((out_audio[:n] - track_audio[:n]) ** 2))
    mse_orig = float(np.mean((out_audio[:n] - orig_audio[:n]) ** 2))
    assert mse_track < mse_orig, (
        f"resound output is closer to original (MSE={mse_orig:.4f}) "
        f"than to replacement track (MSE={mse_track:.4f}); "
        "audio replacement may not have worked"
    )
