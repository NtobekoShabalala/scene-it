"""scripts/build_clips.py --add-negative-segments: append-only new rows."""

import csv
import importlib.util
from pathlib import Path

import pytest

from sceneit import ingest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_clips.py"
_spec = importlib.util.spec_from_file_location("build_clips", SCRIPT)
bc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bc)


def _clean(film_id, start, split):
    return bc._clean_row(film_id, start, False, split, "unverified")


def _manifest_rows():
    return [_clean("caminandes_llamigos", s, "dev") for s in (30.0, 52.0, 74.0, 96.0)] + [
        _clean("gertie_the_dinosaur", s, "dev") for s in (30.0, 283.82, 537.64, 791.46)] + [
        _clean("elephants_dream", s, "test") for s in (30.0, 196.0, 362.0, 528.0)] + [
        _clean("le_squelette_joyeux", s, "test") for s in (30.0, 40.256)]


STORY_ENDS = {"caminandes_llamigos": 136.0, "gertie_the_dinosaur": 831.460136,
              "elephants_dream": 568.0, "le_squelette_joyeux": 80.256}

# The catalogue before the 2026-11-29 negative films, which the fixture above has.
OLD_CATALOGUE = tuple(f for f in ingest.CATALOGUE if f.in_catalogue or f.film_id in STORY_ENDS)


@pytest.fixture
def old_catalogue(monkeypatch):
    monkeypatch.setattr(bc, "CATALOGUE", OLD_CATALOGUE)


def _as_read(rows):
    """Manifest rows as csv.DictReader gives them back (every value a str)."""
    return [{k: str(v) for k, v in r.items()} for r in rows]


def test_story_end_uses_credits_or_duration():
    assert bc.story_end("caminandes_llamigos", 150.1) == 136.0
    assert bc.story_end("gertie_the_dinosaur", 831.46) == 831.46


def test_new_negative_rows_counts_split_and_order(old_catalogue):
    rows = bc.new_negative_rows(_as_read(_manifest_rows()), STORY_ENDS)
    per_film = {f: sum(r["film_id"] == f for r in rows) for f in STORY_ENDS}
    assert per_film == {"caminandes_llamigos": 3, "gertie_the_dinosaur": 16,
                        "elephants_dream": 16, "le_squelette_joyeux": 0}
    assert {r["split"] for r in rows if r["film_id"] == "elephants_dream"} == {"test"}
    assert all(r["distortion_type"] == "clean" and r["in_catalogue"] == "false" for r in rows)
    assert rows[0]["path"] == "data/distorted/caminandes_llamigos_41.0s_clean.mp4"


def test_add_negative_segments_appends_and_is_idempotent(tmp_path, monkeypatch,
                                                         old_catalogue):
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=bc.MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(_manifest_rows())
    before = manifest.read_bytes()
    cut = []
    monkeypatch.setattr(bc, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(bc, "OUT_DIR", tmp_path / "distorted")
    monkeypatch.setattr(bc, "raw_film_path", lambda film_id: Path(f"{film_id}.mp4"))
    monkeypatch.setattr(bc, "film_duration", lambda path: STORY_ENDS[path.stem] + 30.0)
    monkeypatch.setattr(bc, "story_end", lambda film_id, duration: STORY_ENDS[film_id])
    monkeypatch.setattr(bc, "cut_clip", lambda raw, out, start: cut.append(out))

    bc.add_negative_segments()
    after = manifest.read_bytes()
    assert after.startswith(before)                 # old bytes untouched
    assert len(cut) == 35
    with manifest.open(newline="") as fh:
        assert len(list(csv.DictReader(fh))) == 14 + 35

    for out in cut:                                 # the clips now "exist"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.touch()
    bc.add_negative_segments()
    assert manifest.read_bytes() == after           # re-run adds nothing
    assert len(cut) == 35


NEW_FILM = ingest.CatalogueFilm("new_negative", False, "test")


def test_film_with_no_rows_gets_the_whole_rule_split_and_licence(monkeypatch):
    monkeypatch.setattr(bc, "CATALOGUE", (NEW_FILM,))
    monkeypatch.setitem(bc.LICENCES, "new_negative", "public domain (US)")
    rows = bc.new_negative_rows([], {"new_negative": 5000.0})
    assert len(rows) == ingest.N_SEGMENTS_NEGATIVE_MAX
    assert [float(r["true_start_seconds"]) for r in rows] == ingest.negative_segment_starts(5000.0)
    assert {r["split"] for r in rows} == {"test"}
    assert {r["licence"] for r in rows} == {"public domain (US)"}


def test_film_licence_defaults_to_unverified():
    assert bc.film_licence("caminandes_llamigos") == bc.DEFAULT_LICENCE == "unverified"
    assert bc.film_licence("mclintock") == "public domain (US)"


@pytest.mark.parametrize("story_end", [80.256, 136.0, 568.0, 831.460136, 5516.5, 7602.0])
def test_fresh_and_incremental_builds_give_identical_starts(monkeypatch, story_end):
    monkeypatch.setattr(bc, "CATALOGUE", (NEW_FILM,))
    fresh = [spec.start_s for spec in
             ingest.clip_specs_for_film("new_negative", story_end, False, "test")]
    original = _as_read(_clean("new_negative", s, "test")
                        for s in ingest.segment_starts(story_end, ingest.N_SEGMENTS_NEGATIVE))
    added = bc.new_negative_rows(original, {"new_negative": story_end})
    incremental = sorted(float(r["true_start_seconds"]) for r in original + added)
    from_empty = [float(r["true_start_seconds"])
                  for r in bc.new_negative_rows([], {"new_negative": story_end})]
    assert fresh == incremental == from_empty
    assert bc.new_negative_rows(original + _as_read(added), {"new_negative": story_end}) == []


def test_existing_start_off_the_rule_is_refused(monkeypatch):
    monkeypatch.setattr(bc, "CATALOGUE", (NEW_FILM,))
    with pytest.raises(AssertionError, match="off the rule"):
        bc.new_negative_rows(_as_read([_clean("new_negative", 31.0, "test")]),
                             {"new_negative": 568.0})
