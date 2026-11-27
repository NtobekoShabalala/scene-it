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

# Tone. A new pitch every second, not every scene: a 3 s clip can sit inside one
# scene, and a pitch that held for the whole scene gave every such clip the same
# note. The walk is reflected at the band edges rather than clipped, because a
# clipped walk parks on the edge pitch for most of the film and every window
# containing it sounds the same. Why this band: wide enough that two windows
# rarely land on the same three pitches, narrow enough to stay plausible.
TONE_LOWEST_HZ = 160.0
TONE_HIGHEST_HZ = 3200.0
TONE_WALK_SEMITONES = 4.0

# Chirp. Start and sweep rate are drawn per film, so no two films sweep alike.
# Why 0.45: the sweep must stay clear of Nyquist (0.5 x sample rate), otherwise
# it folds back and the film contains frequencies nobody asked for.
CHIRP_LOWEST_START_HZ = 300.0
CHIRP_HIGHEST_START_HZ = 900.0
CHIRP_LOWEST_RATE_HZ_PER_SECOND = 40.0
CHIRP_CEILING_HZ = 0.45 * SAMPLE_RATE_HZ

# Video mix: a per-scene texture sliding sideways, plus a moving bright box.
# Speed and start point are drawn per scene, so two scenes never share the same
# motion; a single global trajectory made every film move identically.
TEXTURE_RANGE = 24
TEXTURE_LOWEST_SHIFT_PIXELS_PER_FRAME = 2
TEXTURE_HIGHEST_SHIFT_PIXELS_PER_FRAME = 5
BOX_WIDTH = 120
BOX_HEIGHT = 90
BOX_LOWEST_STEP_PIXELS = 3
BOX_HIGHEST_STEP_PIXELS = 9
BOX_BRIGHTNESS = 255
LOWEST_CHANNEL_VALUE = 24
HIGHEST_CHANNEL_VALUE = 200

# Colour drift. Each scene's base colour swings once across the scene, so two
# windows of the same scene are not the same picture. Without it a scene was a
# flat colour plus one bright box, and windows a few seconds apart scored as
# near-identical however far the box had moved.
COLOUR_DRIFT_AMPLITUDE = 40.0
COLOUR_DRIFT_CYCLES_PER_SCENE = 1.0

# Seed strides: audio and video draw from independent streams, so changing one
# does not reshuffle the other and invalidate every earlier experiment.
AUDIO_SEED_STRIDE = 104729
VIDEO_SEED_STRIDE = 7919

# One stream per audio component. Sharing one stream made a change to the tone
# walk shift every later noise draw, and made a shorter render differ from the
# start of the full film instead of being its exact prefix.
TONE_SEED_OFFSET = 0
CHIRP_SEED_OFFSET = 1
NOISE_SEED_OFFSET = 2

CRF = 28
ENCODE_PRESET = "veryfast"


@dataclass(frozen=True)
class BoxMotion:
    """Where the bright box starts and how far it moves each frame."""

    start_x: int
    start_y: int
    step_x: int
    step_y: int


@dataclass(frozen=True)
class Scene:
    """One 10 s scene: a drifting base colour under a sliding texture."""

    colour: np.ndarray  # (3,) int16
    drift: np.ndarray  # (3,) float64, amplitude per channel
    drift_phase: np.ndarray  # (3,) float64, radians
    texture: np.ndarray  # (FRAME_HEIGHT, FRAME_WIDTH, 1) int16
    texture_step: int
    box: BoxMotion

    def frame(self, offset: int) -> np.ndarray:
        """Return the BGR frame `offset` frames into this scene."""
        colour = self._colour_at(offset)
        shifted = np.roll(self.texture, offset * self.texture_step, axis=1)
        image = np.clip(colour + shifted, 0, BOX_BRIGHTNESS)
        _draw_moving_box(image, offset, self.box)
        return image.astype(np.uint8)

    def _colour_at(self, offset: int) -> np.ndarray:
        """Base colour for one frame, swinging once across the scene."""
        cycles = COLOUR_DRIFT_CYCLES_PER_SCENE * offset / (
            SCENE_SECONDS * FRAMES_PER_SECOND
        )
        swing = self.drift * np.sin(2.0 * np.pi * cycles + self.drift_phase)
        return (self.colour + swing)[None, None, :]


def _draw_moving_box(image: np.ndarray, offset: int, motion: BoxMotion) -> None:
    """Light up a box that walks across the frame, so nothing stays still."""
    left = (motion.start_x + offset * motion.step_x) % (FRAME_WIDTH - BOX_WIDTH)
    top = (motion.start_y + offset * motion.step_y) % (FRAME_HEIGHT - BOX_HEIGHT)
    image[top : top + BOX_HEIGHT, left : left + BOX_WIDTH] = BOX_BRIGHTNESS


def _build_scene(rng: np.random.Generator) -> Scene:
    colour = rng.integers(LOWEST_CHANNEL_VALUE, HIGHEST_CHANNEL_VALUE, size=3)
    drift_amplitude = rng.uniform(
        COLOUR_DRIFT_AMPLITUDE / 2, COLOUR_DRIFT_AMPLITUDE, size=3
    )
    drift_phase = rng.uniform(0, 2.0 * np.pi, size=3)
    texture = rng.integers(
        -TEXTURE_RANGE,
        TEXTURE_RANGE + 1,
        size=(FRAME_HEIGHT, FRAME_WIDTH, 1),
        dtype=np.int16,
    )
    box = BoxMotion(
        start_x=int(rng.integers(0, FRAME_WIDTH - BOX_WIDTH)),
        start_y=int(rng.integers(0, FRAME_HEIGHT - BOX_HEIGHT)),
        step_x=int(rng.integers(BOX_LOWEST_STEP_PIXELS, BOX_HIGHEST_STEP_PIXELS + 1)),
        step_y=int(rng.integers(BOX_LOWEST_STEP_PIXELS, BOX_HIGHEST_STEP_PIXELS + 1)),
    )
    texture_step = int(
        rng.integers(
            TEXTURE_LOWEST_SHIFT_PIXELS_PER_FRAME,
            TEXTURE_HIGHEST_SHIFT_PIXELS_PER_FRAME + 1,
        )
    )
    assert colour.shape == (3,)
    assert drift_amplitude.shape == (3,)
    assert texture.shape == (FRAME_HEIGHT, FRAME_WIDTH, 1)
    assert (
        TEXTURE_LOWEST_SHIFT_PIXELS_PER_FRAME
        <= texture_step
        <= TEXTURE_HIGHEST_SHIFT_PIXELS_PER_FRAME
    ), "texture speed outside its configured range"
    return Scene(
        colour=colour.astype(np.int16),
        drift=drift_amplitude,
        drift_phase=drift_phase,
        texture=texture,
        texture_step=texture_step,
        box=box,
    )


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


def _audio_rng(
    film_index: int, seed: int, stream_offset: int
) -> np.random.Generator:
    """One independent generator per audio component of one film."""
    return np.random.default_rng(
        seed + (film_index + 1) * AUDIO_SEED_STRIDE + stream_offset
    )


def _fold_into_band(
    semitones: np.ndarray, width_semitones: float
) -> np.ndarray:
    """Reflect semitone offsets that walk past either edge back into the band."""
    period = 2.0 * width_semitones
    position = np.mod(semitones, period)
    return np.where(position > width_semitones, period - position, position)


def _tone_frequencies(
    seconds: float, film_index: int, seed: int
) -> np.ndarray:
    """One pitch per second: a reflected random walk measured in semitones."""
    second_count = max(1, int(math.ceil(seconds)))
    rng = _audio_rng(film_index, seed, TONE_SEED_OFFSET)
    steps = rng.uniform(-TONE_WALK_SEMITONES, TONE_WALK_SEMITONES, second_count)
    band_semitones = 12.0 * math.log2(TONE_HIGHEST_HZ / TONE_LOWEST_HZ)
    walked = _fold_into_band(np.cumsum(steps), band_semitones)
    return TONE_LOWEST_HZ * 2.0 ** (walked / 12.0)


def _chirp_parameters(film_index: int, seed: int) -> tuple[float, float]:
    """Start frequency and sweep rate for one film's chirp.

    The rate is chosen so the sweep ends below `CHIRP_CEILING_HZ` after
    `FILM_SECONDS`, so a full film never aliases. Renders longer than that are
    refused by `build_film`, because their chirp would sweep past Nyquist.
    """
    rng = _audio_rng(film_index, seed, CHIRP_SEED_OFFSET)
    start_hz = float(rng.uniform(CHIRP_LOWEST_START_HZ, CHIRP_HIGHEST_START_HZ))
    highest_rate = (CHIRP_CEILING_HZ - start_hz) / FILM_SECONDS
    lowest_rate = min(CHIRP_LOWEST_RATE_HZ_PER_SECOND, highest_rate)
    rate = float(rng.uniform(lowest_rate, highest_rate))
    return start_hz, rate


def synthesise_audio(
    film_index: int, seconds: float, seed: int = DEFAULT_SEED
) -> np.ndarray:
    """Return mono float32 samples: a tone per second, a chirp, a little noise."""
    sample_count = int(round(seconds * SAMPLE_RATE_HZ))
    time = np.arange(sample_count) / SAMPLE_RATE_HZ

    frequencies = _tone_frequencies(seconds, film_index, seed)
    second_index = np.minimum(time.astype(int), len(frequencies) - 1)
    phase = 2.0 * np.pi * np.cumsum(frequencies[second_index]) / SAMPLE_RATE_HZ
    tone = np.sin(phase)

    start_hz, rate = _chirp_parameters(film_index, seed)
    chirp = np.sin(
        2.0 * np.pi * (start_hz * time + 0.5 * rate * time**2)
    )
    noise = _audio_rng(film_index, seed, NOISE_SEED_OFFSET).standard_normal(
        sample_count
    )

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
    assert seconds <= FILM_SECONDS, (
        "the chirp rate is chosen for FILM_SECONDS; a longer render would "
        "sweep past Nyquist and alias"
    )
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
