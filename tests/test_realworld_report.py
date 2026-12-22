"""scripts/realworld_report.py: groups, rule on vs off, misses and the report's shape."""

import csv
import importlib.util
import sys
from pathlib import Path

from sceneit import realworld
from sceneit.evaluate import ManifestRow, PathResult, Proportion, QueryRecord
from sceneit.fusion import Thresholds

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("realworld_report", SCRIPTS / "realworld_report.py")
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

# Fixed thresholds so the tests do not depend on the generated module.
THRESHOLDS = Thresholds(audio=0.01, landscape=0.1, portrait=0.2)
STRONG = 0.5   # clears every threshold above
WEAK = 0.001   # clears none
NO_AUDIO = PathResult(False, None, None, None, 100.0)


def _record(name, film="one_week", recipe="R1", in_catalogue=True, audio=None,
            video_film="one_week", other_films=STRONG, film_images=5, portrait=True):
    row = ManifestRow(Path(f"data/realworld/clips/{name}.mp4"), film, 10.0, recipe,
                      in_catalogue, realworld.SPLIT, 1.0)
    video = PathResult(True, video_film, 10.2 if video_film else None, STRONG, 50.0,
                       line_valid=True if video_film else None, other_films=other_films,
                       film_images=film_images)
    return QueryRecord(row=row, audio=audio or NO_AUDIO, video=video, portrait=portrait)


def _heard(film="one_week", score=STRONG):
    return PathResult(True, film, 10.0, score, 100.0, line_valid=True)


def test_felix_episodes_are_one_source_and_films_their_own():
    assert rr.source_of(_record("a", film="felix_cat_in_the_swim")) == "felix_cat"
    assert rr.source_of(_record("b", film="one_week")) == "one_week"


def test_cell_shows_k_n_and_interval_or_n_a():
    assert rr.cell(Proportion(1, 1)) == "1/1=1.000[0.207-1.000]"
    assert rr.cell(Proportion(0, 0)) == "0/0=n/a"


def test_path_table_has_one_row_per_group_with_positives_then_all():
    records = [_record("a", recipe="R1"), _record("b", recipe="R2", video_film=None),
               _record("n", film="nosferatu", recipe="R3", in_catalogue=False)]
    lines = rr.path_table("recall", "recipe", records, rr.recipe_of, "recall", THRESHOLDS)
    assert lines == ["recall_by_recipe[3]{recipe,audio,video,fused}:",
                     "  R1,0/0=n/a,1/1=1.000[0.207-1.000],1/1=1.000[0.207-1.000]",
                     "  R2,0/0=n/a,0/1=0.000[0.000-0.793],0/1=0.000[0.000-0.793]",
                     "  all,0/0=n/a,1/2=0.500[0.095-0.905],1/2=0.500[0.095-0.905]"]


def test_change_kind_names_cost_caught_and_other():
    assert rr.change_kind("miss", "located") == rr.COST
    assert rr.change_kind("true_reject", "false_accept") == rr.CAUGHT
    assert rr.change_kind("miss", "wrong_film") == rr.CAUGHT
    assert rr.change_kind("located", "located") == rr.OTHER


def test_the_rule_costs_a_held_still_answer_without_audio():
    on = [_record("held", film_images=1)]
    lines = rr.change_lines(on, rr.evaluate.without_film_images(on), THRESHOLDS)
    assert lines[:3] == [
        "rule_changes[2]{kind,path,clip,on,off,film_images,other_films}:",
        "  cost,video,held.mp4,miss/-,located/one_week,1,0.5000",
        "  cost,fused,held.mp4,miss/-/none,located/one_week/video_only,1,0.5000"]
    assert lines[3:] == ["rule_cost: audio=0 video=1 fused=1",
                         "rule_caught: audio=0 video=0 fused=0",
                         "rule_other: audio=0 video=0 fused=0"]


def test_the_rule_catches_a_still_picture_false_accept():
    on = [_record("neg", film="nosferatu", in_catalogue=False, film_images=1)]
    found = rr.rule_changes(on, rr.evaluate.without_film_images(on), THRESHOLDS)
    assert [(kind, path) for kind, path, *_ in found] == [(rr.CAUGHT, "video"),
                                                         (rr.CAUGHT, "fused")]


def test_rule_table_puts_on_and_off_side_by_side():
    on = [_record("held", recipe="R2", film_images=1)]
    lines = rr.rule_table("recipe", on, rr.evaluate.without_film_images(on), rr.recipe_of,
                          THRESHOLDS)
    assert lines[0].startswith("rule_by_recipe[4]{recipe,path,recall_on,recall_off,")
    assert lines[1] == ("  R2,video,0/1=0.000[0.000-0.793],1/1=1.000[0.207-1.000],"
                        "0/1,0/1,0/0,0/0")


def test_fused_misses_list_both_paths_and_film_images():
    records = [_record("miss", audio=_heard(score=WEAK), film_images=1),
               _record("hit", audio=_heard())]
    lines = rr.miss_lines(records, THRESHOLDS)
    assert lines == ["fused_misses[1]{clip,true_film,recipe,audio,video,film_images,branch}:",
                     "  miss.mp4,one_week,R1,one_week@10.0/0.0010/valid,"
                     "one_week@10.2/0.5000/valid,1,none"]


def test_content_comes_from_the_manifest(tmp_path):
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as fh:
        csv.writer(fh).writerows([realworld.REALWORLD_COLUMNS, [
            "data/realworld/clips/a.mp4", "one_week", "10.0", "R2", "true", "realworld", "cc",
            "R2", "1.0", "portrait", "muted", "title_card", ""]])
    keys = rr.group_keys(realworld.SPLIT, manifest)
    assert list(keys) == ["recipe", "content", "film"]
    assert keys["content"](_record("a", recipe="R2")) == "title_card"
    assert list(rr.group_keys("dev", manifest)) == ["recipe", "film"]


def test_report_shape_from_header_to_help():
    records = [_record("a", audio=_heard()), _record("felix", film="felix_cat_in_the_swim",
                                                     in_catalogue=False, video_film=None)]
    text = rr.format_report(Path("x_realworld_queries.csv"), realworld.SPLIT, records,
                            {"recipe": rr.recipe_of, "film": rr.source_of},
                            rr.evaluate.CsvRule("test", THRESHOLDS))
    lines = text.splitlines()
    assert lines[0] == ("realworld_report: x_realworld_queries.csv split=realworld queries=2 "
                        "positives=1 negatives=1")
    assert lines[1].endswith(" min_film_images=2")
    assert lines[2] == "judged_by: test, portrait threshold 0.2"
    for table in ("recall_by_recipe[", "located_by_film[", "wrong_film_by_film[",
                  "rule_by_recipe[", "rule_changes[0]", "failures[0]", "failures_rule_off[0]",
                  "fused_misses[0]", "negatives[", "fusion_branches[", "fusion_branches_rule_off[",
                  "latency["):
        assert any(line.startswith(table) for line in lines), table
    assert "  felix_cat,fused,0/1,0.000[0.000-0.793],0/1,0.000[0.000-0.793],-" in lines
    assert lines[-2:] == ["help[1]:",
                          "  Run `scripts/realworld_report.py <queries_csv> --split <realworld|dev>`"]
