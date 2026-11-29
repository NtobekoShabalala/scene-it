"""scripts/build_clips.py --add-negative-segments: append-only new rows."""

import csv
import importlib.util
from pathlib import Path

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


def test_story_end_uses_credits_or_duration():
    assert bc.story_end("caminandes_llamigos", 150.1) == 136.0
    assert bc.story_end("gertie_the_dinosaur", 831.46) == 831.46


def test_new_negative_rows_counts_split_and_order():
    rows = bc.new_negative_rows([{k: str(v) for k, v in r.items()} for r in _manifest_rows()],
                                STORY_ENDS)
    per_film = {f: sum(r["film_id"] == f for r in rows) for f in STORY_ENDS}
    assert per_film == {"caminandes_llamigos": 3, "gertie_the_dinosaur": 16,
                        "elephants_dream": 16, "le_squelette_joyeux": 0}
    assert {r["split"] for r in rows if r["film_id"] == "elephants_dream"} == {"test"}
    assert all(r["distortion_type"] == "clean" and r["in_catalogue"] == "false" for r in rows)
    assert rows[0]["path"] == "data/distorted/caminandes_llamigos_41.0s_clean.mp4"


def test_add_negative_segments_appends_and_is_idempotent(tmp_path, monkeypatch):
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
