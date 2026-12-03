"""scripts/preview_realworld_set.py: labels and the grid of middle frames."""

import importlib.util

import numpy as np

from import_ban import SCRIPTS, assert_never_reaches_matcher

_spec = importlib.util.spec_from_file_location("preview_realworld_set",
                                               SCRIPTS / "preview_realworld_set.py")
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)

RECORD = {"film_id": "nosferatu", "in_catalogue": "false", "recipe": "R3",
          "true_start_seconds": "134.378", "content": "normal", "audio": "replaced",
          "notes": "gen v1: seed=1234; crf=25; crop=centre x=0.500; filter=warm; "
                   "music=felix_cat_in_the_swim 200.000+27.200s rms=-22.0dBFS peak=-4.0dBFS"}


def test_never_reaches_the_matcher():
    assert_never_reaches_matcher("preview_realworld_set.py")


def test_label_names_the_clip_and_its_parameters_without_the_seed():
    lines = pv.label_lines(RECORD, 360)
    assert lines[0] == "nosferatu (negative)"
    assert lines[1] == "R3 start 134.4s normal audio=replaced"
    text = " ".join(lines[2:])
    assert "crf=25" in text and "filter=warm" in text and "seed=" not in text
    assert all(len(line) <= 360 // pv.CHAR_PX for line in lines)


def test_label_wraps_every_line_to_a_narrow_tile():
    lines = pv.label_lines(RECORD, 216)
    assert lines[1:3] == ["R3 start 134.4s normal", "audio=replaced"]
    assert all(len(line) <= 216 // pv.CHAR_PX for line in lines)


def test_label_keeps_a_hand_note_out_and_stays_within_its_lines():
    record = RECORD | {"in_catalogue": "true",
                       "notes": "hand pick | gen v1: seed=1; " + "; ".join(["crf=23"] * 40)}
    lines = pv.label_lines(record, 216)
    assert lines[0] == "nosferatu" and "hand pick" not in " ".join(lines)
    assert len(lines) == pv.LABEL_LINES and lines[-1].endswith("...")


def test_labelled_tile_adds_a_strip_below():
    tile = pv.labelled_tile(np.zeros((240, 360, 3), np.uint8), ["a", "b"])
    assert tile.shape == (240 + pv.LABEL_LINES * pv.LINE_PX + pv.GAP_PX, 360, 3)


def test_grid_fills_rows_and_leaves_empty_cells_blank():
    tiles = [np.full((10, 20, 3), 200, np.uint8) for _ in range(7)]
    sheet = pv.grid(tiles, 3)
    gap = pv.GAP_PX
    assert sheet.shape == (3 * (10 + gap) + gap, 3 * (20 + gap) + gap, 3)
    last_row = 2 * (10 + gap) + gap
    assert (sheet[last_row:last_row + 10, gap:gap + 20] == 200).all()
    assert (sheet[last_row:last_row + 10, 2 * (20 + gap) + gap:] == pv.BACKGROUND).all()
