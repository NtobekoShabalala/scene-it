"""scripts/preview_sr1.py: the outline and the crop next to it."""

import numpy as np

from sr1_helpers import recording, sm

import preview_sr1 as pv


def test_the_outline_is_drawn_inside_the_box():
    frame = np.zeros((100, 60, 3), np.uint8)
    out = pv.outlined(frame, sm.Box(0, 20, 60, 40), pv.BOX_BGR)
    rows = np.flatnonzero(out.any(axis=(1, 2)))
    assert (rows[0], rows[-1]) == (20, 59) and not frame.any()
    assert not out[30:50, 10:50].any()


def test_a_tile_shows_the_screen_and_the_v1_crop(monkeypatch):
    r = recording("G")
    frame = np.zeros((r.screen_h, r.screen_w, 3), np.uint8)
    frame[r.box_y:r.box_y + r.box_h] = 200
    monkeypatch.setattr(pv.pr, "middle_frame", lambda path, size: frame)
    tile = pv.tile(r)
    width, height = pv.TILE
    crop = tile[:height, width + pv.pr.GAP_PX:]
    assert tile.shape[1] == 2 * width + pv.pr.GAP_PX
    shown = crop[(crop != pv.pr.BACKGROUND).any(axis=2)]
    assert len(shown) and (shown == 200).all()       # only the clip, no outline and no black bar
    assert (tile[:height, :width] == pv.BOX_BGR).all(axis=2).any()


def test_the_label_names_the_fills():
    assert "above" in pv.label_lines(recording("B"))[2] and len(pv.label_lines(recording("B"))) == 3
