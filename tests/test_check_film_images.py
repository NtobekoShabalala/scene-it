"""scripts/check_film_images.py: identity, rejected answers, landscape groups, refusals."""

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

from sceneit import evaluate, fusion

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports its sibling scripts
_spec = importlib.util.spec_from_file_location("check_film_images",
                                               SCRIPTS / "check_film_images.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)

T = fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2)


def _row(clip, portrait=True, film="film_a", images="3", other="0.5", in_catalogue=True,
         start="10.0", true_film="film_a", valid="true"):
    return {"path": f"data/distorted/{clip}.mp4", "film_id": true_film, "true_start": "10.000",
            "in_catalogue": str(in_catalogue).lower(), "portrait": str(portrait).lower(),
            "video_film": film, "video_start_s": start if film else "",
            "video_confidence": "0.5", "video_other_films": other if film else "",
            "video_line_valid": valid if film else "",
            "video_film_images": images if film else ""}


def _signal(clip, clusters, number="P0"):
    return {"clip": clip, "pass": number, "film_frame_clusters": clusters}


def test_identity_compares_p0_and_counts_blanks():
    rows = [_row("a"), _row("b", film=""), _row("land", portrait=False)]
    signals = [_signal("a", "3"), _signal("a", "1", "P1"), _signal("b", "")]
    assert cf.identity_lines(cf.identity(rows, signals)) == [
        "identity: 2/2 portrait clips (1/1 with a film)"]


def test_identity_names_every_mismatch():
    lines = cf.identity_lines(cf.identity([_row("a")], [_signal("a", "2")]))
    assert lines == ["identity: 0/1 portrait clips (0/1 with a film)",
                     "identity_mismatch: a film_images=3 clusters=2"]


def test_identity_needs_the_same_clips():
    with pytest.raises(AssertionError):
        cf.identity([_row("a")], [_signal("b", "2")])


def test_rejected_by_rule_lists_only_answers_the_rule_alone_rejects():
    rows = [_row("one", images="1"), _row("two", images="2"),
            _row("weak", images="1", other="0.1"), _row("invalid", images="1", valid="false"),
            _row("land", images="1", portrait=False), _row("none", film="")]
    assert [cf.stem(r) for r in cf.rejected_by_rule(rows, T)] == ["one"]


def test_landscape_groups():
    assert cf.group(_row("a")) == cf.RIGHT
    assert cf.group(_row("a", start="12.1")) == cf.WRONG_PLACE
    assert cf.group(_row("a", film="film_b")) == cf.WRONG_FILM
    assert cf.group(_row("a", in_catalogue=False)) == cf.NEGATIVE


def test_landscape_table_pools_the_wrong_answers():
    rows = [_row("a", False, images="5"), _row("b", False, images="1", in_catalogue=False),
            _row("c", False, images="2", film="film_b"), _row("d", False, film=""),
            _row("portrait", images="9")]
    lines = cf.landscape_lines(rows)
    assert lines[0] == "landscape[5]{group,n,min,median,max,below_min_images,below_ci}:"
    assert lines[1].startswith("  right,1,5") and ",0/1," in lines[1]
    assert lines[2].startswith("  wrong_place,0,")
    assert lines[5].startswith("  wrong_pooled,2,1") and ",1/2," in lines[5]


def _write(path, rows, columns=None):
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, columns or rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_main_output_and_errors(tmp_path, capsys):
    rows = [_row("a"), _row("l", portrait=False)]
    queries = _write(tmp_path / "dev_queries.csv", rows, evaluate.EXP7_QUERY_CSV_COLUMNS)
    signals = _write(tmp_path / "signals.csv", [_signal("a", "3")])
    assert cf.main(["--queries-csv", str(queries), "--signals-csv", str(signals)]) == 0
    out = capsys.readouterr().out
    assert "film_images: queries=2 portrait=1 min_film_images=2" in out
    assert "rejected_by_rule[0]{clip,true_film,film,other_films,film_images}:\n  (none)" in out
    later = _write(tmp_path / "later_queries.csv", rows, evaluate.QUERY_CSV_COLUMNS)
    assert cf.main(["--queries-csv", str(later), "--signals-csv", str(signals)]) == 1
    assert "needed: one line per path" in capsys.readouterr().out
    missing = tmp_path / "nope.csv"
    assert cf.main(["--queries-csv", str(missing), "--signals-csv", str(signals)]) == 1
    assert capsys.readouterr().out.startswith("error: ")


def test_main_refuses_test_split_files(tmp_path, capsys):
    path = tmp_path / "x_test_queries.csv"
    assert cf.main(["--queries-csv", str(path), "--signals-csv", "s.csv"]) == 1
    assert "test split is spent" in capsys.readouterr().out
