"""The DCT hash must survive colour edits, separate different images, and
skip flat ones; the windows must tile the frame as 9:16 portraits."""

from itertools import combinations

import cv2
import numpy as np
import pytest

from sceneit import media
from sceneit import video_fingerprint as vf
from sceneit.distort import crop_width_for_height
from sceneit.video_index import HAMMING_MAX

# Colour edits may flip at most this many of the 64 bits.
TEST_INVARIANCE_BITS = 4

IMAGE_WIDTH = 128  # a 16:9 frame at VIDEO_HEIGHT
DISTINCT_IMAGE_COUNT = 20

BRIGHTNESS_SHIFT = 30
CONTRAST_GAIN = 1.3
SATURATION_GAINS = (0.5, 1.5)

# Coarse random field, upscaled so the images look like smooth scenes, not noise.
COARSE_GRID = (6, 10)


def _scene_image(rng, height=media.VIDEO_HEIGHT, width=IMAGE_WIDTH):
    """A seeded RGB image: a coloured gradient plus a few filled rectangles."""
    y, x = np.mgrid[0:height, 0:width]
    image = np.stack(
        [60 + 80 * x / width, 50 + 90 * y / height, 120 - 40 * x / width], axis=-1
    )
    for _ in range(4):
        x0, y0 = rng.integers(0, width - 20), rng.integers(0, height - 15)
        image[y0 : y0 + 15, x0 : x0 + 20] = rng.integers(20, 200, size=3)
    return np.clip(image, 0, 255).astype(np.uint8)


def _random_scene(rng):
    coarse = rng.uniform(0, 255, size=(*COARSE_GRID, 3)).astype(np.float32)
    return cv2.resize(
        coarse, (IMAGE_WIDTH, media.VIDEO_HEIGHT), interpolation=cv2.INTER_CUBIC
    ).clip(0, 255).astype(np.uint8)


def _full_frame_hash(image):
    (window_no, value), = vf.frame_hashes(image, with_windows=False)
    assert window_no == vf.FULL_FRAME_WINDOW
    return value


def _edit(image, gain=1.0, shift=0.0, saturation=1.0):
    pixels = image.astype(np.float64)
    gray = vf.luma(image)[..., None]
    pixels = gray + saturation * (pixels - gray)
    return np.clip(pixels * gain + shift, 0, 255).astype(np.uint8)


# --- invariance and separation ------------------------------------------------


@pytest.mark.parametrize(
    "edit",
    [
        {"shift": BRIGHTNESS_SHIFT},
        {"shift": -BRIGHTNESS_SHIFT},
        {"gain": CONTRAST_GAIN},
        {"saturation": SATURATION_GAINS[0]},
        {"saturation": SATURATION_GAINS[1]},
    ],
)
def test_hash_barely_changes_under_colour_edits(rng, edit):
    image = _scene_image(rng)
    distance = vf.hamming(_full_frame_hash(image), _full_frame_hash(_edit(image, **edit)))
    assert distance <= TEST_INVARIANCE_BITS


def test_different_images_are_far_apart(rng):
    hashes = [_full_frame_hash(_random_scene(rng)) for _ in range(DISTINCT_IMAGE_COUNT)]
    closest = min(vf.hamming(a, b) for a, b in combinations(hashes, 2))
    assert closest > HAMMING_MAX


def test_hash_has_64_bits_and_about_half_set(rng):
    value = _full_frame_hash(_scene_image(rng))
    assert value < 1 << vf.HASH_BITS
    # Median threshold: 32 coefficients are above the median of 64 distinct values.
    assert bin(value).count("1") == vf.HASH_BITS // 2


def test_luma_uses_bt601_weights():
    pixel = np.array([[[255, 0, 0]]], dtype=np.uint8)
    assert vf.luma(pixel)[0, 0] == pytest.approx(0.299 * 255)


# --- flat frames ----------------------------------------------------------------


@pytest.mark.parametrize("level", [0, 128])
def test_flat_frames_are_skipped(level):
    flat = np.full((media.VIDEO_HEIGHT, IMAGE_WIDTH, 3), level, dtype=np.uint8)
    assert vf.frame_hashes(flat, with_windows=True) == []


def test_textured_frame_gives_full_frame_and_every_window(rng):
    hashes = vf.frame_hashes(_random_scene(rng), with_windows=True)
    window_count = len(vf.window_boxes(IMAGE_WIDTH, media.VIDEO_HEIGHT))
    assert [w for w, _ in hashes] == list(range(window_count + 1))


# --- window geometry -------------------------------------------------------------


@pytest.mark.parametrize("width", [128, 96, 98, 108, 172])
def test_windows_are_portrait_9x16_inside_frame_edge_to_edge(width):
    height = media.VIDEO_HEIGHT
    boxes = vf.window_boxes(width, height)
    expected_width = crop_width_for_height(height)
    for x0, w in boxes:
        assert w == expected_width
        assert w / height == pytest.approx(9 / 16, abs=1 / height)
        assert 0 <= x0 and x0 + w <= width
    assert boxes[0][0] == 0
    assert boxes[-1][0] + boxes[-1][1] == width


@pytest.mark.parametrize("width", [128, 96, 98, 108, 172])
def test_windows_step_by_stride_except_the_flush_right_one(width):
    starts = [x0 for x0, _ in vf.window_boxes(width, media.VIDEO_HEIGHT)]
    steps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(step == vf.WINDOW_STRIDE_PX for step in steps[:-1])
    assert 0 < steps[-1] <= vf.WINDOW_STRIDE_PX


@pytest.mark.parametrize(
    "width, expected_count",
    [(128, 23), (172, 34), (108, 18), (96, 15), (98, 16)],
)
def test_window_count_per_catalogue_width(width, expected_count):
    assert len(vf.window_boxes(width, media.VIDEO_HEIGHT)) == expected_count


def test_frame_exactly_one_window_wide_has_one_window():
    width = crop_width_for_height(media.VIDEO_HEIGHT)
    assert vf.window_boxes(width, media.VIDEO_HEIGHT) == [(0, width)]


def test_windows_refuse_frame_narrower_than_portrait():
    with pytest.raises(AssertionError):
        vf.window_boxes(crop_width_for_height(media.VIDEO_HEIGHT) - 2, media.VIDEO_HEIGHT)


def test_is_portrait():
    assert vf.is_portrait(np.zeros((72, 40, 3)))
    assert not vf.is_portrait(np.zeros((72, 128, 3)))
