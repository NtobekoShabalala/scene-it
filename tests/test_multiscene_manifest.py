"""scripts/multiscene_manifest.py: one row per scene, read back as clips."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import multiscene_manifest as mm  # noqa: E402


def make_clip(starts=(100.0, 200.0), films=None, name="a.mp4", **changes) -> mm.MultiClip:
    films = films or ("one_week",) * len(starts)
    scenes = tuple(mm.Scene(f, s, 5.0 * i, 5.0 * (i + 1), 0.25)
                   for i, (f, s) in enumerate(zip(films, starts)))
    clip = mm.MultiClip(Path("data/multiscene/clips") / name, mm.ONE_FILM, str(len(starts)),
                        mm.PORTRAIT, mm.MUTED, None, True, "unverified", "note, with comma", scenes)
    return replace(clip, **changes)


def test_round_trip(tmp_path):
    clips = [make_clip(), make_clip((50.0, 40.0, 60.0), name="b.mp4", same_shape=True)]
    path = tmp_path / "manifest.csv"
    path.write_text(mm.manifest_text(clips))
    assert mm.load_multiscene(path) == clips


def test_one_row_per_scene_with_clip_and_film_times():
    lines = mm.manifest_text([make_clip()]).splitlines()
    assert lines[0].split(",") == list(mm.COLUMNS)
    assert len(lines) == 3
    assert ",2,5.0,10.0,one_week,200.0," in lines[2]


@pytest.mark.parametrize("starts,films,order", [
    ((100.0, 200.0), None, mm.FILM_ORDER),
    ((200.0, 100.0), None, mm.SHUFFLED),
    ((100.0,), None, mm.NO_ORDER),
    ((200.0, 100.0), ("a", "b"), mm.NO_ORDER),            # one scene each: nothing to order
    ((200.0, 10.0, 300.0, 20.0), ("a", "b", "a", "b"), mm.FILM_ORDER),
    ((200.0, 30.0, 300.0, 20.0), ("a", "b", "a", "b"), mm.SHUFFLED),
])
def test_scene_order_is_judged_per_film(starts, films, order):
    assert make_clip(starts, films).order == order


def test_offset_is_the_film_time_at_clip_time_zero():
    scene = mm.Scene("one_week", 100.0, 4.0, 8.0, speed=1.25)
    assert scene.offset_s == 95.0
    assert scene.film_end_s == 105.0


def test_other_splits_are_refused(tmp_path):
    path = tmp_path / "manifest.csv"
    path.write_text(mm.manifest_text([make_clip()]).replace(",dev,", ",test,"))
    with pytest.raises(AssertionError, match="only dev"):
        mm.load_multiscene(path)


def test_a_clip_whose_rows_are_apart_is_refused(tmp_path):
    header, *rows = mm.manifest_text([make_clip(), make_clip(name="b.mp4")]).splitlines()
    path = tmp_path / "manifest.csv"
    path.write_text("\n".join([header, rows[0], rows[2], rows[1], rows[3]]) + "\n")
    with pytest.raises(AssertionError):
        mm.load_multiscene(path)
