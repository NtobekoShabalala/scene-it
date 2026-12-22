"""scripts/sr1_manifest.py: halves, layouts per segment, and the disk stop."""

from collections import Counter, namedtuple
from dataclasses import replace

import pytest

from sr1_helpers import recording, segment, sm

SEGMENTS = [segment(f"film_{f}", 30.0 * n, known=False, half=half)
            for f, count in (("x", 20), ("y", 7)) for n in range(count)
            for half in [sm.DESIGN if n < sm.design_count(count) else sm.HELD_OUT]]


def write_dev_manifest(path):
    lines = ["path,film_id,true_start_seconds,distortion_type,in_catalogue,split,licence"]
    for film, count, known in (("cat", 5, "true"), ("out", 20, "false")):
        for n in range(count):
            for kind in ("clean", "crop916c", "grade"):
                lines.append(f"{film}_{n}_{kind}.mp4,{film},{n * 20}.0,{kind},{known},dev,x")
    lines.append("secret.mp4,cat,999.0,clean,true,test,x")
    path.write_text("\n".join(lines) + "\n")
    return path


def test_segments_are_split_by_seed_and_never_from_the_test_split(tmp_path):
    manifest = write_dev_manifest(tmp_path / "manifest.csv")
    segments = sm.load_segments(1234, manifest)
    assert Counter((s.film_id, s.half) for s in segments) == {
        ("cat", sm.DESIGN): 3, ("cat", sm.HELD_OUT): 2,
        ("out", sm.DESIGN): 10, ("out", sm.HELD_OUT): 10}
    assert all(s.start_s != 999.0 for s in segments)
    assert segments == sm.load_segments(1234, manifest)
    assert segments != sm.load_segments(1, manifest)


def test_portrait_layouts_use_the_cropped_clip():
    s = segment()
    assert {name for name in sm.LAYOUTS if s.source(name) == s.portrait} == {"A", "A0", "B", "C"}


def test_every_outsider_gets_four_layouts_and_every_layout_the_same_share():
    dealt = sm.outsider_layouts(SEGMENTS)
    assert len(dealt) == 27 and all(len(set(v)) == 4 for v in dealt.values())
    assert not any("A0" in v for v in dealt.values())
    for film, low, high in (("film_x", 10, 10), ("film_y", 3, 4)):
        counts = Counter(name for s in SEGMENTS if s.film_id == film for name in dealt[s.name])
        assert set(counts) == set(sm.OUTSIDER_LAYOUTS)
        assert low <= min(counts.values()) and max(counts.values()) <= high
    design = Counter(name for s in SEGMENTS if s.half == sm.DESIGN for name in dealt[s.name])
    assert set(design.values()) == {7}


def test_catalogue_segments_are_in_every_layout():
    clips = sm.clip_list([segment("cat", 1.0)] + SEGMENTS)
    assert [layout for layout, s in clips if s.film_id == "cat"] == list(sm.LAYOUTS)


def test_layouts_b_and_h_and_held_out_segments_are_never_in_the_design_set():
    some = [recording(layout, half=half) for layout in sm.LAYOUTS
            for half in (sm.DESIGN, sm.HELD_OUT)]
    chosen = sm.design_set(some)
    assert {r.layout for r in chosen} == set(sm.LAYOUTS) - {"B", "H"}
    assert {r.half for r in chosen} == {sm.DESIGN}
    assert {r.group for r in some if r.layout in "BH"} == {sm.UNSEEN}


def test_a_row_must_say_what_fills_the_free_pixels():
    row = recording("B")
    with pytest.raises(AssertionError):
        replace(row, below_fill="")
    with pytest.raises(AssertionError):
        replace(row, below_px=row.below_px + 2)


def test_stops_below_4_gb_of_free_disk(monkeypatch):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(sm.shutil, "disk_usage", lambda folder: usage(0, 0, 4 * 10 ** 9))
    sm.check_free_space()
    monkeypatch.setattr(sm.shutil, "disk_usage", lambda folder: usage(0, 0, 4 * 10 ** 9 - 1))
    with pytest.raises(sm.DiskFullError, match="4.0 GB of disk is free, below the 4 GB limit"):
        sm.check_free_space()
