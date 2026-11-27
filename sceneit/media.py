"""Canonical audio and video decoding for both indexing and querying.

Every path through the pipeline — index and query — calls these functions.
The constants below are the single source of truth for the decoding parameters;
changing them here changes them everywhere.
"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np

# Audio: 16 kHz mono. Matches the synthetic generator and halves the memory of
# a 48 kHz decode. The fingerprint will downsample further if it needs to.
# Placeholder: confirm against the fingerprint experiments.
SAMPLE_RATE_HZ = 16_000

# Stream: never load a whole film into RAM; decode in 30 s bursts.
CHUNK_SECONDS = 30

# Video: 5 fps is enough temporal resolution for a scene-level fingerprint
# and keeps per-frame RAM at FRAME_WIDTH × FRAME_HEIGHT × 3 ≈ 7 kB.
# Placeholder: the final values will come from fingerprint experiments.
VIDEO_FPS = 5
FRAME_WIDTH = 64
FRAME_HEIGHT = 36  # 64 × 9/16 rounded; scale=64:36 stretches non-16:9 content

# Assumption: input video is at least FRAME_WIDTH × FRAME_HEIGHT pixels.
# All catalogue films satisfy this. If clips ever fall below this, the scale
# filter will upscale; fix by adding force_original_aspect_ratio=decrease + pad.


def has_audio(path: Path | str) -> bool:
    """Return True if the file contains at least one audio stream.

    Raises RuntimeError if ffprobe cannot open the file (missing, unreadable,
    or ffprobe itself is not installed). A file that opens successfully but has
    no audio stream returns False without raising.
    """
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {path}: {result.stderr.strip()}"
        )
    return bool(result.stdout.strip())


def audio_chunks(
    path: Path | str,
    chunk_seconds: int = CHUNK_SECONDS,
) -> Iterator[np.ndarray]:
    """Yield mono float32 chunks decoded at SAMPLE_RATE_HZ.

    Yields nothing if the file has no audio stream. Each chunk is a 1-D
    float32 array; the last chunk may be shorter than chunk_seconds × SAMPLE_RATE_HZ.

    Safe to abandon early: breaking out of the loop kills the ffmpeg process
    and waits for it to exit before returning.
    """
    if not has_audio(path):
        return

    chunk_samples = chunk_seconds * SAMPLE_RATE_HZ
    bytes_per_chunk = chunk_samples * 4  # float32 = 4 bytes per sample

    # stderr goes to a temp file so a verbose error burst cannot fill the pipe
    # buffer and deadlock the read loop on stdout.
    stderr_file = tempfile.TemporaryFile()
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "a:0",  # first audio stream, explicitly
            "-ac",
            "1",  # mono
            "-ar",
            str(SAMPLE_RATE_HZ),
            "-f",
            "f32le",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=stderr_file,
    )
    assert process.stdout is not None

    try:
        while True:
            raw = process.stdout.read(bytes_per_chunk)
            if not raw:
                break
            yield np.frombuffer(raw, dtype=np.float32).copy()
    finally:
        try:
            process.stdout.close()
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        process.wait()
        stderr_file.seek(0)
        error_output = stderr_file.read()
        stderr_file.close()

    # Reached only on normal exhaustion; GeneratorExit from an early break
    # propagates past this point without executing it.
    if process.returncode != 0:
        raise RuntimeError(
            f"ffmpeg audio decode failed for {path}: "
            f"{error_output.decode(errors='replace')}"
        )


def video_frames(path: Path | str) -> Iterator[np.ndarray]:
    """Yield RGB uint8 frames at VIDEO_FPS fps, scaled to FRAME_WIDTH × FRAME_HEIGHT.

    Each frame is a (FRAME_HEIGHT, FRAME_WIDTH, 3) uint8 array in row-major order.

    Safe to abandon early: breaking out of the loop kills the ffmpeg process
    and waits for it to exit before returning.
    """
    bytes_per_frame = FRAME_WIDTH * FRAME_HEIGHT * 3  # rgb24

    stderr_file = tempfile.TemporaryFile()
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "v:0",  # first video stream, explicitly
            "-vf",
            f"fps={VIDEO_FPS},scale={FRAME_WIDTH}:{FRAME_HEIGHT}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=stderr_file,
    )
    assert process.stdout is not None

    try:
        while True:
            raw = process.stdout.read(bytes_per_frame)
            if len(raw) < bytes_per_frame:
                break
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(
                FRAME_HEIGHT, FRAME_WIDTH, 3
            ).copy()
            yield frame
    finally:
        try:
            process.stdout.close()
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        process.wait()
        stderr_file.seek(0)
        error_output = stderr_file.read()
        stderr_file.close()

    # Reached only on normal exhaustion; GeneratorExit from an early break
    # propagates past this point without executing it.
    if process.returncode != 0:
        raise RuntimeError(
            f"ffmpeg video decode failed for {path}: "
            f"{error_output.decode(errors='replace')}"
        )
