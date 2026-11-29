"""scripts/rescore_queries.py: --csv-rows-only keeps the CSV's clips."""

import csv
import importlib.util
from pathlib import Path

from sceneit.evaluate import ManifestRow

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "rescore_queries.py"
_spec = importlib.util.spec_from_file_location("rescore_queries", SCRIPT)
rq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rq)


def _row(name):
    return ManifestRow(path=Path(f"data/distorted/{name}.mp4"), film_id="f", true_start_s=1.0,
                       distortion_type="clean", in_catalogue=True, split="dev")


def test_rows_in_csv_keeps_csv_clips_and_counts_the_rest(tmp_path):
    out = tmp_path / "q.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["path", "film_id"])
        writer.writerow(["data/distorted/a.mp4", "f"])
    kept, left_out = rq.rows_in_csv([_row("a"), _row("new")], out)
    assert kept == [_row("a")]
    assert left_out == 1


def test_missing_fusion_inputs_names_the_columns(tmp_path):
    old = tmp_path / "old.csv"
    with old.open("w", newline="") as fh:
        csv.writer(fh).writerow(["path", "audio_film"])
    assert rq.missing_fusion_inputs(old) == ["audio_line_valid", "video_line_valid",
                                            "video_other_films"]
    new = tmp_path / "new.csv"
    with new.open("w", newline="") as fh:
        csv.writer(fh).writerow(["path", "audio_line_valid", "video_line_valid",
                                 "video_other_films"])
    assert rq.missing_fusion_inputs(new) == []
