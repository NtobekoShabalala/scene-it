"""scripts/check_fusion_inputs.py: matcher fusion inputs against F0c values."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("check_fusion_inputs",
                                               SCRIPTS / "check_fusion_inputs.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)
LP = cf.f0c.LinePass
EMPTY = cf.f0c.EMPTY_LINE_PASS


def _row(path, group, p0):
    return cf.f0c.LineRow(path, "f", "clean", True, group, "correct", (p0, EMPTY, EMPTY))


def test_compare_counts_matches_and_lists_mismatches():
    video = LP("f", 1.0, 1.0, 0.5, 10.0, 100.0, True, 50, 0.1, 0.4125, 0.1)
    audio = LP("f", 1.0, 1.0, 0.5, 10.0, 100.0, False)
    rows = [_row("v.mp4", "video_portrait", video), _row("a.mp4", "audio", audio),
            _row("none.mp4", "video_landscape", EMPTY)]
    queries = {
        "v.mp4": {"video_other_films": "0.412500", "video_line_valid": "false"},
        "a.mp4": {"audio_line_valid": "false"},
        "none.mp4": {"video_other_films": "", "video_line_valid": ""},
    }
    counts, mismatches = cf.compare(queries, rows)
    assert counts == {"video_other_films": [2, 2], "video_line_valid": [1, 2],
                      "audio_line_valid": [1, 1]}
    assert mismatches == [("v.mp4", "video_line_valid", "false", "true")]


def test_missing_clip_is_a_mismatch():
    rows = [_row("gone.mp4", "audio", LP("f", 1.0, 1.0, 0.5, 10.0, 100.0, True))]
    counts, mismatches = cf.compare({}, rows)
    assert counts["audio_line_valid"] == [0, 1]
    assert mismatches == [("gone.mp4", "audio_line_valid", None, "true")]


def test_main_error(tmp_path, capsys):
    assert cf.main([str(tmp_path / "no.csv"), str(tmp_path / "no.csv")]) == 1
    assert capsys.readouterr().out.startswith("error: ")
    with pytest.raises(SystemExit):
        cf.main(["--nope"])
