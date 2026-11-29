"""scripts/compare_query_csvs.py: per-clip identity of two query CSVs."""

import csv
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "compare_query_csvs.py"
_spec = importlib.util.spec_from_file_location("compare_query_csvs", SCRIPT)
cq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cq)

COLUMNS = ("path", "audio_film", "audio_latency_ms", "video_confidence")


def _write(path, rows, columns=COLUMNS):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        writer.writerows(rows)
    return path


def test_identical_rows_ignore_latency(tmp_path):
    before = _write(tmp_path / "b.csv", [("a.mp4", "x", "10.0", "0.5"), ("b.mp4", "y", "11.0", "0.1")])
    after = _write(tmp_path / "a.csv", [("b.mp4", "y", "99.0", "0.1"), ("a.mp4", "x", "5.0", "0.5")])
    lines = cq.report(before, after).splitlines()
    assert lines[2:4] == ["identical: 2/2", "differences[0]{path,column,before,after}:"]


def test_differing_cells_are_listed(tmp_path):
    before = _write(tmp_path / "b.csv", [("a.mp4", "x", "1", "0.5"), ("b.mp4", "y", "1", "0.1")])
    after = _write(tmp_path / "a.csv", [("a.mp4", "z", "1", "0.6"), ("b.mp4", "y", "1", "0.1")])
    lines = cq.report(before, after).splitlines()
    assert lines[2:6] == [
        "identical: 1/2",
        "differences[2]{path,column,before,after}:",
        "  a.mp4,audio_film,x,z",
        "  a.mp4,video_confidence,0.5,0.6",
    ]


def test_different_columns_or_clips_are_errors(tmp_path):
    before = _write(tmp_path / "b.csv", [("a.mp4", "x", "1", "0.5")])
    other_columns = _write(tmp_path / "c.csv", [("a.mp4", "x", "1")], COLUMNS[:3])
    other_clips = _write(tmp_path / "d.csv", [("z.mp4", "x", "1", "0.5")])
    with pytest.raises(cq.CompareError, match="columns differ"):
        cq.differences(before, other_columns)
    with pytest.raises(cq.CompareError, match="clips differ"):
        cq.differences(before, other_clips)


def test_common_columns_compares_shared_columns_and_lists_the_rest(tmp_path):
    before = _write(tmp_path / "b.csv", [("a.mp4", "x", "10.0", "0.5")])
    after = _write(tmp_path / "a.csv", [("a.mp4", "z", "10.0", "0.5", "B")],
                   columns=COLUMNS + ("audio_route",))
    with pytest.raises(cq.CompareError):
        cq.report(before, after)                     # strict by default
    lines = cq.report(before, after, common=True).splitlines()
    assert lines[2] == "columns_not_compared[1]: audio_route"
    assert lines[3] == "identical: 0/1"
    assert "  a.mp4,audio_film,x,z" in lines


def test_common_rows_compares_shared_clips_and_counts_the_rest(tmp_path):
    before = _write(tmp_path / "b.csv", [("a.mp4", "x", "1", "0.5"), ("gone.mp4", "x", "1", "0.5")])
    after = _write(tmp_path / "a.csv", [("a.mp4", "x", "9", "0.5"),
                                        ("n1.mp4", "y", "1", "0.1"), ("n2.mp4", "y", "1", "0.1")])
    with pytest.raises(cq.CompareError, match="clips differ"):
        cq.report(before, after)                     # strict by default
    lines = cq.report(before, after, common_rows=True).splitlines()
    assert lines[2:6] == [
        "only_in_before: 1",
        "only_in_after: 2",
        "identical: 1/1",
        "differences[0]{path,column,before,after}:",
    ]
