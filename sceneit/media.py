"""Canonical audio and video decoding for both indexing and querying.

Every path through the pipeline — index and query — calls these functions.
The constants below are the single source of truth for the decoding parameters;
changing them here changes them everywhere.
"""

from __future__ import annotations

import json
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

# Video: 5 fps is enough temporal resolution for a scene-level fingerprint.
# Placeholder: the final value will come from fingerprint experiments.
VIDEO_FPS = 5

# Video is decoded at a fixed height with its aspect ratio kept (width =
# height × source aspect, rounded to even, as ffmpeg's scale=-2:H does), so 4:3,
# 16:9 and 9:16 content are never stretched. 72 px leaves a 40 px wide 9:16
# window, enough for a 32×32 hash grid. Sizes are in decoded pixels (after any
# rotation flag; SAR is ignored), matching how distort.py cuts its crops.
# Placeholder: the final value will come from fingerprint experiments.
VIDEO_HEIGHT = 72

# Scaled widths are rounded to a multiple of this (ffmpeg's "-2").
VIDEO_WIDTH_MULTIPLE = 2

RGB_CHANNELS = 3

# Rotation flags (degrees) that turn a stored picture on its side.
QUARTER_TURNS = (90, 270)


class DecodeError(RuntimeError):
    """ffmpeg could not decode the file's audio or video (a fault of the file)."""


def _ffprobe_stream(path: Path | str, selector: str, entries: str,
                    output_format: str = "csv=p=0") -> str:
    """Return ffprobe's output for one stream's entries (csv: '' if no stream).

    Raises RuntimeError if ffprobe cannot open the file (missing, unreadable,
    or ffprobe itself is not installed).
    """
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            selector,
            "-show_entries",
            f"stream={entries}",
            "-of",
            output_format,
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {path}: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def has_audio(path: Path | str) -> bool:
    """Return True if the file has a first audio stream (a:0).

    A file that opens but has no audio stream returns False without raising.
    """
    return bool(_ffprobe_stream(path, "a:0", "codec_type"))


def has_video(path: Path | str) -> bool:
    """Return True if the file has a first video stream (v:0)."""
    return bool(_ffprobe_stream(path, "v:0", "codec_type"))


def _rotation_degrees(stream: dict) -> int:
    """The stream's rotation flag as 0-359 degrees (0 without a flag)."""
    rotations = [data["rotation"] for data in stream.get("side_data_list", [])
                 if "rotation" in data]
    return round(float(rotations[0])) % 360 if rotations else 0


def video_size(path: Path | str) -> tuple[int, int]:
    """Return (width, height) of the first video stream as ffmpeg decodes it.

    Phones store upright video sideways with a rotation flag, and ffmpeg turns
    the frames when decoding, so a quarter turn swaps the stored sizes. The
    sample aspect ratio is still ignored.
    """
    output = _ffprobe_stream(path, "v:0", "width,height:stream_side_data=rotation", "json")
    streams = json.loads(output)["streams"]
    assert streams, f"no video stream in {path}"
    width, height = streams[0]["width"], streams[0]["height"]
    if _rotation_degrees(streams[0]) in QUARTER_TURNS:
        return height, width
    return width, height


def frame_rate(path: Path | str) -> float:
    """Average frames per second of the first video stream (ffprobe avg_frame_rate).

    The average, not r_frame_rate: on interlaced DVD video r_frame_rate is the
    field rate (felix_busts_a_bubble: 60000/1001 against 30000/1001).
    """
    output = _ffprobe_stream(path, "v:0", "avg_frame_rate")
    assert output, f"no video stream in {path}"
    numerator, denominator = (int(v) for v in output.splitlines()[0].split("/"))
    assert denominator > 0 and numerator > 0, f"no frame rate for {path}: {output!r}"
    return numerator / denominator


def scaled_width(source_width: int, source_height: int) -> int:
    """Width after scaling to VIDEO_HEIGHT with the aspect kept, rounded to even."""
    multiple = VIDEO_WIDTH_MULTIPLE
    width = round(source_width * VIDEO_HEIGHT / (source_height * multiple)) * multiple
    return max(multiple, width)


def audio_chunks(
    path: Path | str,
    chunk_seconds: int = CHUNK_SECONDS,
) -> Iterator[np.ndarray]:
    """Yield mono float32 chunks decoded at SAMPLE_RATE_HZ.

    Yields nothing if the file has no audio stream. Each chunk is a 1-D
    float32 array; the last chunk may be shorter than chunk_seconds × SAMPLE_RATE_HZ.

    No probe before decoding (step F3b): ffmpeg is started at once. Without
    an audio stream, `-map a:0` matches nothing and ffmpeg exits non-zero
    with no output; only then is has_audio asked, to tell "no audio" (yield
    nothing) from a real decode error (raise). So the extra ffprobe runs
    only for files with no audio or that fail to decode.

    Safe to abandon early: breaking out of the loop kills the ffmpeg process
    and waits for it to exit before returning.
    """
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

    yielded = False
    try:
        while True:
            raw = process.stdout.read(bytes_per_chunk)
            if not raw:
                break
            yielded = True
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
        if not yielded and not has_audio(path):
            return
        raise DecodeError(
            f"ffmpeg audio decode failed for {path}: "
            f"{error_output.decode(errors='replace')}"
        )


def video_frames(path: Path | str) -> Iterator[np.ndarray]:
    """Yield RGB uint8 frames at VIDEO_FPS fps, VIDEO_HEIGHT px tall, aspect kept.

    Each frame is a (VIDEO_HEIGHT, scaled_width(w, h), 3) uint8 array. Raises
    AssertionError if the source is shorter than VIDEO_HEIGHT: never upscale.

    Safe to abandon early: breaking out of the loop kills the ffmpeg process
    and waits for it to exit before returning.
    """
    source_width, source_height = video_size(path)
    assert source_height >= VIDEO_HEIGHT, (
        f"{path} is {source_height} px tall, below VIDEO_HEIGHT={VIDEO_HEIGHT}; "
        "refusing to upscale"
    )
    width = scaled_width(source_width, source_height)
    bytes_per_frame = width * VIDEO_HEIGHT * RGB_CHANNELS  # rgb24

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
            f"fps={VIDEO_FPS},scale={width}:{VIDEO_HEIGHT}",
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
                VIDEO_HEIGHT, width, RGB_CHANNELS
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
        raise DecodeError(
            f"ffmpeg video decode failed for {path}: "
            f"{error_output.decode(errors='replace')}"
        )
