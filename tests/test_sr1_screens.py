"""scripts/sr1_screens.py: where the clip sits and what is drawn over it."""

import numpy as np
import pytest

from sr1_helpers import WIDE, job, sm

import sr1_screens as ss

TALL_FILM, WIDE_FILM = (640, 480), (1920, 804)
SEEDS = range(20)


@pytest.mark.parametrize("layout", sm.LAYOUTS)
@pytest.mark.parametrize("size", [TALL_FILM, WIDE, WIDE_FILM])
def test_the_box_is_even_and_inside_the_screen(layout, size):
    for seed in SEEDS:
        where = ss.place(layout, np.random.default_rng(seed), size)
        box, (width, height) = where.box, where.screen
        assert all(v % 2 == 0 for v in box) and box.x == 0 and box.w == width
        assert box.y >= 0 and box.y + box.h <= height
        if layout not in sm.PORTRAIT_LAYOUTS:
            assert box.h == pytest.approx(width * size[1] / size[0], abs=1)


def test_layout_a_never_varies_its_box():
    boxes = {ss.place(layout, np.random.default_rng(seed), WIDE).box
             for layout in ("A", "A0") for seed in SEEDS}
    assert boxes == {sm.Box(0, 0, 602, 1184)}


def test_layout_b_always_leaves_320_px_and_says_what_fills_them():
    belows = set()
    for seed in SEEDS:
        where = ss.place("B", np.random.default_rng(seed), WIDE)
        above = where.box.y
        below = 1600 - above - 1280
        belows.add(below)
        assert where.box == sm.Box(0, above, 720, 1280) and above + below == 320
        assert f"app bar {below} px" in where.below_fill
        assert (f"status strip {above} px" in where.above_fill) if above else not where.above_fill
        assert sum(h for _, h, _ in where.bars) == 320
    assert len(belows) > 5


def test_overlays_are_only_drawn_where_a_layout_has_them():
    drawn = {layout: ss.overlay_picture(layout, j.where, j.look) is not None
             for layout in sm.LAYOUTS for j in [job(layout)]}
    assert [name for name, yes in drawn.items() if not yes] == ["A0", "G", "H"]
    assert "progress" not in job("A0").look and "progress" not in job("F").look


def test_reel_overlays_sit_right_low_left_and_on_top():
    j = job("A")
    alpha = ss.overlay_picture("A", j.where, j.look)[:, :, 3] > 0
    height, width = 1184, 602
    assert alpha[: height // 8].any()                                      # icons on top
    assert alpha[height // 2: height * 9 // 10, width * 85 // 100:].any()  # buttons at the right
    assert alpha[height * 85 // 100: height - 10, : width // 3].any()      # caption lower left
    assert not alpha[height:].any()                                        # nothing on the bar
    assert alpha.mean() < 0.05


def test_page_text_stays_off_the_clip():
    j = job("F", size=TALL_FILM)
    alpha = ss.overlay_picture("F", j.where, j.look)[:, :, 3]
    box = j.where.box
    assert not alpha[box.y:box.y + box.h].any() and alpha.any()
