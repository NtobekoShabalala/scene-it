"""The synthetic film generator must be deterministic and produce playable files."""

import json
import shutil
import subprocess

import numpy as np
import pytest

from sceneit import synthetic
from sceneit.config import DEFAULT_SEED


def test_frame_count_matches_duration():
    frames = list(synthetic.synthesise_frames(0, 4.0, seed=DEFAULT_SEED))

    assert len(frames) == 4 * synthetic.FRAMES_PER_SECOND


def test_frames_have_the_expected_shape_and_type():
    frame = next(synthetic.synthesise_frames(0, 1.0, seed=DEFAULT_SEED))

    assert frame.shape == (synthetic.FRAME_HEIGHT, synthetic.FRAME_WIDTH, 3)
    assert frame.dtype == np.uint8


def test_frames_are_deterministic():
    first = list(synthetic.synthesise_frames(2, 2.0, seed=DEFAULT_SEED))
    second = list(synthetic.synthesise_frames(2, 2.0, seed=DEFAULT_SEED))

    assert len(first) == len(second)
    for left, right in zip(first, second, strict=True):
        np.testing.assert_array_equal(left, right)


def test_different_films_look_different():
    first_film = next(synthetic.synthesise_frames(0, 1.0, seed=DEFAULT_SEED))
    second_film = next(synthetic.synthesise_frames(1, 1.0, seed=DEFAULT_SEED))

    assert not np.array_equal(first_film, second_film)


def test_audio_has_the_expected_length_and_range():
    audio = synthetic.synthesise_audio(0, 3.0, seed=DEFAULT_SEED)

    assert audio.shape == (3 * synthetic.SAMPLE_RATE_HZ,)
    assert audio.dtype == np.float32
    assert np.max(np.abs(audio)) <= 1.0
    assert np.max(np.abs(audio)) > 0.1, "audio is silent"


def test_audio_is_deterministic():
    first = synthetic.synthesise_audio(3, 2.0, seed=DEFAULT_SEED)
    second = synthetic.synthesise_audio(3, 2.0, seed=DEFAULT_SEED)

    np.testing.assert_array_equal(first, second)


def test_audio_differs_between_films():
    first_film = synthetic.synthesise_audio(0, 3.0, seed=DEFAULT_SEED)
    second_film = synthetic.synthesise_audio(1, 3.0, seed=DEFAULT_SEED)

    assert not np.array_equal(first_film, second_film)


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)
def test_build_film_writes_a_playable_file(tmp_path):
    film_path = synthetic.build_film(
        0, tmp_path / "film_01.mp4", seconds=2.0, seed=DEFAULT_SEED
    )

    assert film_path.stat().st_size > 0
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type",
            "-of",
            "json",
            str(film_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(probe.stdout)

    assert float(report["format"]["duration"]) == pytest.approx(2.0, abs=0.2)
    codecs = {stream["codec_type"] for stream in report["streams"]}
    assert codecs == {"video", "audio"}
