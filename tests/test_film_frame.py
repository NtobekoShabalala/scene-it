"""sceneit.film_frame: one display JPEG of a film at t seconds.

The frame must be the source frame at t exactly: checked against a sequential
decode of every frame (no seeking), frame n at n / fps from the first frame.

(The index's 5 fps decode, media.video_frames, keeps the last source frame of
each 0.2 s bin, so it cannot pick out the frame at t; index and query sample
alike, so start_s is still in this time base.)
"""

import shutil
import subprocess

import cv2
import numpy as np
import pytest

from sceneit import film_frame, synthetic
from sceneit.config import DEFAULT_SEED

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")

FILM_SECONDS = 10.0
# Synthetic films are 640×360 at synthetic.FRAMES_PER_SECOND.
FILM_WIDTH, FILM_HEIGHT = 640, 360
# Frames either side of the expected one that it must beat.
NEIGHBOURS = 3


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("film_frame")
    return synthetic.build_film(0, tmp / "film.mp4", seconds=FILM_SECONDS, seed=DEFAULT_SEED)


def _lavfi(path, size, extra_filter=None):
    command = ["ffmpeg", "-v", "error", "-f", "lavfi",
               "-i", f"testsrc=duration=3:size={size}:rate=10"]
    if extra_filter:
        command += ["-vf", extra_filter]
    subprocess.run([*command, str(path)], check=True)
    return path


def _decode(jpeg: bytes) -> np.ndarray:
    """RGB pixels of a JPEG."""
    image = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def test_the_filter_trims_then_scales_to_display_pixels():
    assert film_frame.frame_filter(2.0, 640) == (
        "trim=start=2.000,"
        "scale=w='trunc(min(640,min(iw*sar,iw))/2)*2':h='trunc(ow/dar/2)*2',setsar=1")


@pytest.mark.parametrize("t_s, seek, trim", [(5.0, "3.000", "trim=start=2.000"),
                                             (0.5, "0.000", "trim=start=0.500"),
                                             (0.0, "0.000", "trim=start=0.000")])
def test_the_seek_lands_early_and_the_trim_finds_t(t_s, seek, trim):
    command = film_frame.frame_command("film.mp4", t_s, 640)
    assert command[command.index("-ss") + 1] == seek
    assert command[command.index("-vf") + 1].startswith(trim + ",")
    assert command[-1] == "pipe:1" and command[command.index("-frames:v") + 1] == "1"


def _sequential_frames(film, wanted: range) -> dict[int, np.ndarray]:
    """Frames numbered in `wanted`, from a decode of every frame in order."""
    frame_bytes = FILM_WIDTH * FILM_HEIGHT * 3
    process = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(film), "-map", "v:0",
                                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                               stdout=subprocess.PIPE)
    frames, number = {}, 0
    while len(raw := process.stdout.read(frame_bytes)) == frame_bytes:
        if number in wanted:
            frames[number] = np.frombuffer(raw, np.uint8).reshape(
                FILM_HEIGHT, FILM_WIDTH, 3).astype(np.float64)
        number += 1
    process.stdout.close()
    process.wait()
    return frames


@pytest.mark.parametrize("t_s", [0.0, 2.2, 3.04, 4.4, 9.8])
def test_the_frame_at_t_is_the_sequential_decodes_frame_at_t(film, t_s):
    expected = round(t_s * synthetic.FRAMES_PER_SECOND)
    frames = _sequential_frames(film, range(expected - NEIGHBOURS, expected + NEIGHBOURS + 1))
    still = _decode(film_frame.film_frame_jpeg(film, t_s)).astype(np.float64)
    distances = {number: np.abs(still - frame).mean() for number, frame in frames.items()}
    assert min(distances, key=distances.get) == expected


def test_a_wide_frame_is_bounded_and_keeps_its_aspect(film):
    assert _decode(film_frame.film_frame_jpeg(film, 1.0)).shape[:2] == (360, 640)
    assert _decode(film_frame.film_frame_jpeg(film, 1.0, max_width=320)).shape[:2] == (180, 320)


def test_non_square_pixels_come_out_at_display_size(tmp_path):
    dvd = _lavfi(tmp_path / "dvd.mp4", "720x480", "setsar=8/9")
    assert _decode(film_frame.film_frame_jpeg(dvd, 1.0)).shape[:2] == (480, 640)


def test_a_small_film_is_never_upscaled(tmp_path):
    small = _lavfi(tmp_path / "small.mp4", "320x240")
    assert _decode(film_frame.film_frame_jpeg(small, 1.0)).shape[:2] == (240, 320)


def test_past_the_last_frame_there_is_no_frame(film):
    with pytest.raises(film_frame.NoFrameError):
        film_frame.film_frame_jpeg(film, FILM_SECONDS - 0.01)


def test_a_file_ffmpeg_cannot_read_is_a_runtime_error(tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_text("not a video")
    with pytest.raises(RuntimeError) as info:
        film_frame.film_frame_jpeg(junk, 1.0)
    assert not isinstance(info.value, film_frame.NoFrameError)
