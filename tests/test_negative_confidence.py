"""scripts/negative_confidence.py: highest negative score, per measure."""

import csv
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "negative_confidence.py"
_spec = importlib.util.spec_from_file_location("negative_confidence", SCRIPT)
nc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nc)

COLUMNS = ("in_catalogue", "portrait", "audio_confidence", "video_confidence",
           "audio_tight_inliers", "audio_query_hashes")


def _write(path, rows, columns=COLUMNS):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        writer.writerows(rows)
    return path


def test_report_takes_highest_over_negatives_only(tmp_path):
    rows = [
        ("true", "false", "0.9", "0.9", "90", "100"),   # positive: ignored
        ("false", "false", "0.02", "0.05", "1", "100"),
        ("false", "true", "0.01", "0.30", "4", "100"),
    ]
    csv_path = _write(tmp_path / "after.csv", rows)
    lines = nc.report(csv_path, csv_path).splitlines()
    assert lines[0] == "negatives: before=2 after=2"
    assert lines[2:7] == [
        "  audio_votes,0.0200 n=2,0.0200 n=2",
        "  audio_tight,0.0400 n=2,0.0400 n=2",
        "  video_all,0.3000 n=2,0.3000 n=2",
        "  video_landscape,0.0500 n=1,0.0500 n=1",
        "  video_portrait,0.3000 n=1,0.3000 n=1",
    ]


def test_older_csv_without_tight_inliers_is_not_available(tmp_path):
    old = _write(tmp_path / "before.csv", [("false", "false", "0.02", "0.05")], COLUMNS[:4])
    new = _write(tmp_path / "after.csv", [("false", "false", "0.02", "0.05", "1", "100")])
    lines = nc.report(old, new).splitlines()
    assert lines[3] == "  audio_tight,n/a n=0,0.0100 n=1"


def test_audio_votes_use_pair_votes_column_from_experiment_4c(tmp_path):
    columns = COLUMNS + ("audio_pair_votes",)
    # audio_confidence is now the tight ratio (0.01); pair votes give 0.05.
    new = _write(tmp_path / "4c.csv", [("false", "false", "0.01", "0.05", "1", "100", "5")], columns)
    old = _write(tmp_path / "4b.csv", [("false", "false", "0.02", "0.05", "1", "100")])
    lines = nc.report(old, new).splitlines()
    assert lines[2] == "  audio_votes,0.0200 n=1,0.0500 n=1"
