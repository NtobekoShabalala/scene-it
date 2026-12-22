"""scripts/check_query_clip.py: the seeded draw and the comparison."""

import importlib.util
import sys
from pathlib import Path

import pytest

from sceneit import evaluate, fusion, query
from sceneit.evaluate import ManifestRow, QueryRecord

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_query_clip.py"
_spec = importlib.util.spec_from_file_location("check_query_clip", _SCRIPT)
cq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cq)

RESULT = query.PathResult(True, "film_a", 10.00049, 0.9, 5.0, speed=1.0, line_valid=True,
                          other_films=0.9)
NOTHING = query.PathResult(True, None, None, 0.0, 5.0)


def _record(n, distortion="clean", in_catalogue=True, audio=RESULT):
    kind = "" if in_catalogue else "neg_"
    row = ManifestRow(Path(f"{kind}c{n:02d}_{distortion}.mp4"), "film_a", 10.0, distortion,
                      in_catalogue, "dev")
    return QueryRecord(row=row, audio=audio, video=NOTHING, portrait=False)


RECORDS = [_record(n, d, c) for n in range(5) for d in ("clean", "grade")
           for c in (True, False)]


def test_draw_covers_every_group_and_is_seeded():
    picked = cq.draw(RECORDS, 8, seed=1234)
    assert len({id(r) for r in picked}) == 8
    assert {(r.row.in_catalogue, r.row.distortion_type) for r in picked} == {
        (c, d) for c in (True, False) for d in ("clean", "grade")}
    paths = [r.row.path for r in cq.draw(RECORDS[::-1], 8, seed=1234)]
    assert [r.row.path for r in picked] == paths


def test_draw_refuses_more_groups_than_clips():
    with pytest.raises(AssertionError, match="4 groups"):
        cq.draw(RECORDS, 3, seed=1234)


def test_csv_and_live_decisions_compare_at_the_csv_precision():
    record = _record(1)
    info = query.ClipInfo(10.0, False, True)
    answer = query.build_answer(info, RESULT, NOTHING, fusion.DEFAULT_THRESHOLDS)
    assert cq.csv_decision(record) == cq.live_decision(answer) == (
        "film_a", 10.0, fusion.AUDIO_ONLY)


def test_report_counts_and_marks_differences():
    a, b = ("film_a", 10.0, "agree"), (None, None, "none")
    lines = cq.format_report([(_record(1), a, a), (_record(2), b, a)], 1234).splitlines()
    assert lines[:2] == ["seed: 1234", "identical: 1/2"]
    assert lines[3] == "  c01_clean.mp4,true,film_a/10.0/agree,film_a/10.0/agree,yes"
    assert lines[4] == "  c02_clean.mp4,true,-/-/none,film_a/10.0/agree,NO"


def test_a_csv_from_before_ms2_stops_with_a_clear_message(tmp_path, monkeypatch, capsys):
    old = tmp_path / "old_dev_queries.csv"
    old.write_text(",".join(evaluate.EXP7_QUERY_CSV_COLUMNS) + "\n")
    monkeypatch.setattr(sys, "argv", ["check_query_clip.py", str(old)])
    assert cq.main() == 1
    out = capsys.readouterr().out
    assert "one line per path (CSV from before MS-2)" in out and "help[1]:" in out
