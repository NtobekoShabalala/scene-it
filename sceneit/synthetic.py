"""Deterministic synthetic films.

They exist so the matcher can be measured before any real footage is available.
Every sample and every frame comes from a seed, so a clip's true start time is
known exactly and two runs produce identical input. Synthetic footage is easier
to match than real film; treat any result from it as plumbing validation, not as
an accuracy claim.
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile

from sceneit.config import DEFAULT_SEED

# Why 6: enough films to have some indexed and some deliberately left out as
# negative queries, while a full rebuild still finishes in about a minute.
FILM_COUNT = 6

# Why 120 s: several 3-30 s clips fit in one film, and rebuilding stays cheap.
# Real films are longer; this is a stand-in sized for this machine.
FILM_SECONDS = 120

# Why 10 s: clips are 3-30 s, so some sit wholly inside one scene and some
# straddle a scene change. Matching across a change is the interesting case.
SCENE_SECONDS = 10

FRAMES_PER_SECOND = 25
FRAME_WIDTH = 640
FRAME_HEIGHT = 360

# Why 16000: a common speech-band rate; the audio fingerprint downsamples to
# this anyway, and 16 kHz halves the memory of a 48 kHz decode.
SAMPLE_RATE_HZ = 16000

# Audio mix. The three amplitudes sum to 0.65, so the mix cannot clip.
TONE_AMPLITUDE = 0.35
CHIRP_AMPLITUDE = 0.25
NOISE_AMPLITUDE = 0.05
BASE_TONE_HZ = 220.0
CHIRP_START_HZ = 400.0
CHIRP_RATE_HZ_PER_SECOND = 300.0

# Video mix: a per-scene texture sliding sideways, plus a moving bright box.
# The box changes every frame, the texture makes each film's picture distinct.
TEXTURE_RANGE = 24
TEXTURE_SHIFT_PIXELS_PER_FRAME = 3
BOX_WIDTH = 120
BOX_HEIGHT = 90
BOX_STEP_X = 7
BOX_STEP_Y = 5
BOX_BRIGHTNESS = 255
LOWEST_CHANNEL_VALUE = 24
HIGHEST_CHANNEL_VALUE = 200

# Seed strides: audio and video draw from independent streams, so changing one
# does not reshuffle the other and invalidate every earlier experiment.
AUDIO_SEED_STRIDE = 104729
VIDEO_SEED_STRIDE = 7919

CRF = 28
ENCODE_PRESET = "veryfast"


@dataclass(frozen=True)
class Scene:
    """One 10 s scene: a flat base colour under a sliding texture."""

    base: np.ndarray  # (FRAME_HEIGHT, FRAME_WIDTH, 3) int16
    texture: np.ndarray  # (FRAME_HEIGHT, FRAME_WIDTH, 1) int16

    def frame(self, offset: int) -> np.ndarray:
        """Return the BGR frame `offset` frames into this scene."""
        shifted = np.roll(
            self.texture, offset * TEXTURE_SHIFT_PIXELS_PER_FRAME, axis=1
        )
        image = np.clip(self.base + shifted, 0, BOX_BRIGHTNESS)
        _draw_moving_box(image, offset)
        return image.astype(np.uint8)


def _draw_moving_box(image: np.ndarray, offset: int) -> None:
    """Light up a box that walks across the frame, so nothing stays still."""
    left = (offset * BOX_STEP_X) % (FRAME_WIDTH - BOX_WIDTH)
    top = (offset * BOX_STEP_Y) % (FRAME_HEIGHT - BOX_HEIGHT)
    image[top : top + BOX_HEIGHT, left : left + BOX_WIDTH] = BOX_BRIGHTNESS


def _build_scene(rng: np.random.Generator) -> Scene:
    colour = rng.integers(LOWEST_CHANNEL_VALUE, HIGHEST_CHANNEL_VALUE, size=3)
    base = np.broadcast_to(
        colour.astype(np.int16), (FRAME_HEIGHT, FRAME_WIDTH, 3)
    ).copy()
    texture = rng.integers(
        -TEXTURE_RANGE,
        TEXTURE_RANGE + 1,
        size=(FRAME_HEIGHT, FRAME_WIDTH, 1),
        dtype=np.int16,
    )
    assert base.shape == (FRAME_HEIGHT, FRAME_WIDTH, 3)
    assert texture.shape == (FRAME_HEIGHT, FRAME_WIDTH, 1)
    return Scene(base=base, texture=texture)


def synthesise_frames(
    film_index: int, seconds: float, seed: int = DEFAULT_SEED
) -> Iterator[np.ndarray]:
    """Yield frames for one film, in order, one scene at a time."""
    frame_count = int(round(seconds * FRAMES_PER_SECOND))
    frames_per_scene = SCENE_SECONDS * FRAMES_PER_SECOND
    rng = np.random.default_rng(seed + (film_index + 1) * VIDEO_SEED_STRIDE)

    current_scene_index = -1
    for frame_index in range(frame_count):
        scene_index = frame_index // frames_per_scene
        if scene_index != current_scene_index:
            scene = _build_scene(rng)
            current_scene_index = scene_index
        yield scene.frame(frame_index - scene_index * frames_per_scene)


def _scene_frequencies(film_index: int, scene_count: int) -> np.ndarray:
    """Pitches in semitone steps, so neighbouring scenes and films differ."""
    semitones = (film_index * 5 + np.arange(scene_count) * 2) % 24
    return BASE_TONE_HZ * 2.0 ** (semitones / 12.0)


def synthesise_audio(
    film_index: int, seconds: float, seed: int = DEFAULT_SEED
) -> np.ndarray:
    """Return mono float32 samples: a tone per scene, a chirp, a little noise."""
    sample_count = int(round(seconds * SAMPLE_RATE_HZ))
    rng = np.random.default_rng(seed + (film_index + 1) * AUDIO_SEED_STRIDE)

    time = np.arange(sample_count) / SAMPLE_RATE_HZ
    scene_count = max(1, math.ceil(seconds / SCENE_SECONDS))
    frequencies = _scene_frequencies(film_index, scene_count)
    scene_index = np.minimum((time // SCENE_SECONDS).astype(int), scene_count - 1)

    phase = 2.0 * np.pi * np.cumsum(frequencies[scene_index]) / SAMPLE_RATE_HZ
    tone = np.sin(phase)
    chirp = np.sin(
        2.0
        * np.pi
        * (CHIRP_START_HZ * time + 0.5 * CHIRP_RATE_HZ_PER_SECOND * time**2)
    )
    noise = rng.standard_normal(sample_count)

    audio = (
        TONE_AMPLITUDE * tone + CHIRP_AMPLITUDE * chirp + NOISE_AMPLITUDE * noise
    )
    assert audio.shape == (sample_count,)
    return np.clip(audio, -1.0, 1.0).astype(np.float32)


def _ffmpeg_command(wav_path: Path, film_path: Path) -> list[str]:
    """Build the ffmpeg call that muxes piped raw frames with the wav audio."""
    return [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{FRAME_WIDTH}x{FRAME_HEIGHT}",
        "-r",
        str(FRAMES_PER_SECOND),
        "-i",
        "pipe:0",
        "-i",
        str(wav_path),
        "-c:v",
        "libx264",
        "-preset",
        ENCODE_PRESET,
        "-crf",
        str(CRF),
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(film_path),
    ]


def _encode_film(
    frames: Iterator[np.ndarray], wav_path: Path, film_path: Path
) -> None:
    """Feed frames into ffmpeg one at a time; never hold the film in memory."""
    process = subprocess.Popen(
        _ffmpeg_command(wav_path, film_path),
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdin is not None
    assert process.stderr is not None

    try:
        for frame in frames:
            assert frame.shape == (FRAME_HEIGHT, FRAME_WIDTH, 3)
            process.stdin.write(frame.tobytes())
    except BrokenPipeError:
        pass
    finally:
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass

    error_output = process.stderr.read()
    if process.wait() != 0:
        raise RuntimeError(
            f"ffmpeg failed for {film_path}: {error_output.decode(errors='replace')}"
        )


def film_id(film_index: int) -> str:
    """Stable identifier, e.g. film_03. The manifest uses the same string."""
    return f"film_{film_index + 1:02d}"


def build_film(
    film_index: int,
    film_path: Path,
    *,
    seconds: float = FILM_SECONDS,
    seed: int = DEFAULT_SEED,
) -> Path:
    """Write one synthetic film to `film_path` and return the path."""
    film_path = Path(film_path)
    film_path.parent.mkdir(parents=True, exist_ok=True)
    audio = synthesise_audio(film_index, seconds, seed)

    with tempfile.TemporaryDirectory() as temporary_directory:
        wav_path = Path(temporary_directory) / "audio.wav"
        soundfile.write(wav_path, audio, SAMPLE_RATE_HZ, subtype="PCM_16")
        _encode_film(
            synthesise_frames(film_index, seconds, seed), wav_path, film_path
        )

    return film_path


def build_all_films(
    output_directory: Path,
    *,
    seconds: float = FILM_SECONDS,
    seed: int = DEFAULT_SEED,
) -> list[Path]:
    """Write every synthetic film and return the paths in film order."""
    output_directory = Path(output_directory)
    return [
        build_film(
            film_index,
            output_directory / f"{film_id(film_index)}.mp4",
            seconds=seconds,
            seed=seed,
        )
        for film_index in range(FILM_COUNT)
    ]


if __name__ == "__main__":
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/raw")
    for written_path in build_all_films(output):
        print(written_path)
