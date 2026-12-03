"""sceneit/realworld.py: the real-world manifest reader and the seal on the frozen set."""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

from import_ban import BANNED
from sceneit import realworld

CHECKSUMS = Path("docs/realworld_checksums.txt")
MANIFEST = Path("data/realworld/manifest.csv")
PLAN = Path("data/realworld/plan.csv")
CLIPS = [Path("data/realworld/clips/R1_a.mp4"), Path("data/realworld/clips/R6_b.mp4")]
RECORDS = [
    ["data/realworld/clips/R1_a.mp4", "film_a", "12.500", "R1", "true", "realworld", "cc",
     "R1", "1.0", "portrait", "original", "normal", "gen v1: seed=1234"],
    ["data/realworld/clips/R6_b.mp4", "film_b", "40.000", "R6", "false", "realworld", "cc",
     "R6", "0.8", "landscape", "original", "plain", "gen v1: seed=1234"],
]


@pytest.fixture
def sealed(tmp_path, monkeypatch):
    """A frozen two-clip set in a temp project dir; returns its manifest rows."""
    monkeypatch.chdir(tmp_path)
    CLIPS[0].parent.mkdir(parents=True)
    with MANIFEST.open("w", newline="") as fh:
        csv.writer(fh).writerows([realworld.REALWORLD_COLUMNS, *RECORDS])
    PLAN.write_text("plan\n")
    for i, clip in enumerate(CLIPS):
        clip.write_bytes(bytes([i]) * 100)
    CHECKSUMS.parent.mkdir()
    CHECKSUMS.write_text("\n".join(realworld.checksum_lines([MANIFEST, PLAN, *CLIPS])) + "\n")
    return realworld.load_realworld_manifest(MANIFEST)


def test_reader_gives_recipe_speed_and_labels(sealed):
    first, second = sealed
    assert first.path == CLIPS[0] and first.true_start_s == 12.5 and first.in_catalogue
    assert (second.recipe, second.speed, second.orientation, second.audio, second.content) == (
        "R6", 0.8, "landscape", "original", "plain")


def test_reader_refuses_another_header(tmp_path):
    path = tmp_path / "m.csv"
    path.write_text("path,film_id\n")
    with pytest.raises(AssertionError):
        realworld.load_realworld_manifest(path)


def test_checksums_read_back_as_written(sealed):
    listed = realworld.read_checksums(CHECKSUMS)
    assert listed == {p.as_posix(): realworld.sha256_of(p) for p in [MANIFEST, PLAN, *CLIPS]}


def test_seal_holds_for_the_untouched_set(sealed):
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed) == []


def test_seal_finds_one_changed_byte(sealed):
    data = bytearray(CLIPS[1].read_bytes())
    data[50] ^= 1
    CLIPS[1].write_bytes(bytes(data))
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed) == [
        f"{CLIPS[1].as_posix()}: sha256 differs from {CHECKSUMS}"]


def test_seal_finds_a_missing_file(sealed):
    PLAN.unlink()
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed) == [
        f"{PLAN.as_posix()}: listed in {CHECKSUMS} but missing"]


def test_seal_finds_a_manifest_clip_that_was_never_frozen(sealed):
    extra = realworld.Row(Path("data/realworld/clips/R2_c.mp4"), "film_c", 1.0, "R2", True,
                          "realworld", "R2", 1.0, "portrait", "muted", "dark")
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed + [extra]) == [
        f"data/realworld/clips/R2_c.mp4: not in {CHECKSUMS}"]


def test_seal_finds_a_frozen_clip_missing_from_the_manifest(sealed):
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed[:1]) == [
        f"{CLIPS[1].as_posix()}: frozen but not in {MANIFEST}"]


def test_seal_needs_the_plan_and_manifest_listed(sealed):
    CHECKSUMS.write_text("\n".join(realworld.checksum_lines(CLIPS)) + "\n")
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed) == [
        f"{MANIFEST.as_posix()}: not in {CHECKSUMS}", f"{PLAN.as_posix()}: not in {CHECKSUMS}"]


def test_seal_refuses_a_set_that_was_never_frozen(sealed):
    CHECKSUMS.unlink()
    assert realworld.seal_errors(CHECKSUMS, MANIFEST, sealed) == [
        f"{CHECKSUMS} not found: the set is not frozen"]


def test_never_reaches_the_matcher():
    code = "import sys, sceneit.realworld; print('\\n'.join(sys.modules))"
    loaded = set(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                check=True).stdout.split())
    assert "sceneit.realworld" in loaded and not loaded & BANNED
