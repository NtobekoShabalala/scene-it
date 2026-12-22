"""scripts/find_video_box.py on drawn frames: what each cue sees, and when it is not sure."""

import shutil
import subprocess

import cv2
import numpy as np
import pytest

from sr1_helpers import sm

import find_video_box as fv

HEIGHT, WIDTH, FRAMES = 780, 360, 20
CLIP = sm.Box(0, 250, WIDTH, 200)
TOLERANCE_PX = 2


def moving(box, seed=1):
    """(frames, h, w) of a picture that changes and has fine detail."""
    rng = np.random.default_rng(seed)
    coarse = rng.integers(60, 200, (FRAMES, box.h // 20 + 1, box.w // 20 + 1)).astype(np.uint8)
    big = np.stack([cv2.resize(c, (box.w, box.h), interpolation=cv2.INTER_LINEAR) for c in coarse])
    return np.clip(big + rng.normal(0, 8, big.shape), 40, 255).astype(np.uint8)


def screen(ground, box=CLIP, clip=None):
    out = np.full((FRAMES, HEIGHT, WIDTH), ground, np.uint8)
    out[:, box.y:box.y + box.h, box.x:box.x + box.w] = moving(box) if clip is None else clip
    return out


def edges(box):
    return box.x, box.y, box.x + box.w, box.y + box.h


def close(box, true, tolerance=TOLERANCE_PX):
    """Every edge within tolerance of the true one."""
    return box is not None and all(abs(a - b) <= tolerance for a, b in zip(edges(box), edges(true)))


@pytest.mark.parametrize("ground", [0, 14, 252])
def test_a_clip_on_a_flat_screen_is_found_by_every_cue(ground):
    found = fv.find_in_frames(screen(ground))
    for cue in (fv.CHANGE, fv.BORDERS, fv.COMBINED):
        assert close(found[cue].box, CLIP), (cue, found[cue])


def test_a_bar_below_a_portrait_clip():
    box = sm.Box(0, 0, WIDTH, 700)
    assert close(fv.find_in_frames(screen(14, box))[fv.COMBINED].box, box)


def over_blurred_copy(clip):
    """clip in front of a tall, blurred copy of itself."""
    behind = np.stack([cv2.GaussianBlur(cv2.resize(f, (WIDTH, HEIGHT)), (0, 0), 14) for f in clip])
    behind[:, CLIP.y:CLIP.y + CLIP.h] = clip
    return behind


def test_a_blurred_copy_behind_needs_the_sharpness_cue_and_either_sign():
    """The clip is brighter than its copy on the left and darker on the right."""
    clip = np.clip(moving(CLIP).astype(int) + np.where(np.arange(WIDTH) < WIDTH / 2, 45, -45),
                   0, 255).astype(np.uint8)
    behind = over_blurred_copy(moving(CLIP))
    behind[:, CLIP.y:CLIP.y + CLIP.h] = clip
    found = fv.find_in_frames(behind)
    assert found[fv.CHANGE].verdict != fv.BOX
    assert close(found[fv.SHARP].box, CLIP, tolerance=4) and close(found[fv.COMBINED].box, CLIP)
    lines = fv.border_strengths(behind)[:, CLIP.y]
    assert max(lines[fv.RISES], lines[fv.FALLS]) < fv.BORDER_LINE_SHARE < lines[fv.EITHER]


def test_a_film_that_is_soft_in_places_is_not_cut_to_its_sharp_part():
    box = sm.Box(0, 0, WIDTH, 700)
    frames = screen(14, box)
    soft = np.stack([cv2.GaussianBlur(f, (0, 0), 6) for f in frames[:, :400]])
    frames[:, :395] = soft[:, :395]
    found = fv.find_in_frames(frames)
    assert found[fv.SHARP].box.y > 300
    assert close(found[fv.COMBINED].box, box)


def test_a_sky_that_stands_still_is_kept_up_to_the_next_straight_border():
    frames = screen(0)
    for x in range(WIDTH):      # hills: the sky does not end in a straight line
        frames[:, CLIP.y:CLIP.y + 70 + round(25 * np.sin(x / 20)), x] = 150
    found = fv.find_in_frames(frames)
    assert found[fv.CHANGE].box.y >= CLIP.y + 45
    assert close(found[fv.COMBINED].box, CLIP)


def test_an_edge_at_the_edge_of_the_screen_is_not_pulled_inwards():
    """A straight line inside the film, 10 px from the side, is not the film's side."""
    frames = screen(0)
    frames[:, CLIP.y:CLIP.y + CLIP.h, WIDTH - 12:WIDTH - 10] = 255
    assert close(fv.find_in_frames(frames)[fv.COMBINED].box, CLIP)


def test_equal_lines_side_by_side_give_the_middle_one():
    assert fv.middle_of_ties(np.array([0, 1, 1, 1, 0.5])) == 2
    assert fv.middle_of_ties(np.array([0.2, 0.9, 0.3])) == 1


def test_the_next_border_outwards_is_the_nearest_one():
    lines = np.zeros(101)
    lines[[10, 30, 80]] = 0.9
    assert fv.next_outwards(50, lines, upwards=True) == 30
    assert fv.next_outwards(50, lines, upwards=False) == 80
    assert fv.next_outwards(5, lines, upwards=True) is None
    assert fv.settle((50, 60), lines, outwards=True) == (30, 80)
    assert fv.settle((50, 60), lines, outwards=False) is None


def test_overlays_that_stand_still_do_not_split_the_clip():
    box = sm.Box(0, 0, WIDTH, 700)
    frames = screen(14, box)
    frames[:, 330:360, 20:340] = 255     # a caption as wide as the clip, for 30 rows
    assert close(fv.find_in_frames(frames)[fv.COMBINED].box, box)


def test_the_whole_screen_and_not_sure_are_different_answers():
    full = sm.Box(0, 0, WIDTH, HEIGHT)
    assert fv.find_in_frames(screen(0, full))[fv.COMBINED] == fv.Found(fv.WHOLE)
    still = np.repeat(moving(full)[:1], FRAMES, axis=0)
    assert fv.find_in_frames(still)[fv.COMBINED] == fv.Found(fv.NOT_SURE)


def test_an_edge_without_a_straight_border_is_not_sure():
    """The picture fades out into the black screen, so nothing says where it ends."""
    frames = screen(0).astype(np.float32)
    fade = np.zeros(HEIGHT, np.float32)
    fade[CLIP.y:CLIP.y + CLIP.h] = np.sin(np.linspace(0, np.pi, CLIP.h)) ** 2
    frames *= fade[None, :, None]
    assert fv.find_in_frames(frames.astype(np.uint8))[fv.COMBINED] == fv.Found(fv.NOT_SURE)


def test_small_or_thin_boxes_are_not_believed():
    assert not fv.believable(sm.Box(0, 0, 360, 60), WIDTH, HEIGHT)
    assert not fv.believable(sm.Box(0, 0, 90, 90), WIDTH, HEIGHT)
    assert fv.believable(sm.Box(0, 0, 360, 150), WIDTH, HEIGHT)


def test_a_found_answer_has_a_box_only_for_the_box_verdict():
    with pytest.raises(AssertionError):
        fv.Found(fv.WHOLE, CLIP)
    with pytest.raises(AssertionError):
        fv.Found(fv.BOX)


def test_longest_block_bridges_small_holes_only():
    on = np.zeros(100, bool)
    on[10:30] = on[33:60] = on[80:90] = True
    assert fv.longest_block(on) == (10, 60)
    assert fv.longest_block(np.zeros(5, bool)) is None


def test_boxes_come_back_in_even_screen_pixels():
    found = fv.scaled_up(fv.Found(fv.BOX, sm.Box(0, 101, 360, 201)), (360, 783), (602, 1310))
    assert found.box == sm.Box(0, 168, 602, 338)
    assert fv.sample_size(602, 1310) == (360, 783) and fv.sample_size(202, 360) == (202, 360)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")
def test_find_box_on_a_real_file(tmp_path):
    path = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=600x340:rate=10:duration=4", "-vf",
                    "pad=600:1300:0:400:black", "-qp", "10", str(path)], check=True)
    found = fv.find_box(path)
    assert set(found) == set(fv.CUES)
    assert close(found[fv.COMBINED].box, sm.Box(0, 400, 600, 340), tolerance=4)
