"""scripts/milestone_report.py: failures, per-segment false accepts, branches, latency, compare."""

import importlib.util
import sys
from pathlib import Path

from sceneit.evaluate import ManifestRow, PathResult, Proportion, QueryRecord
from sceneit.fusion import Thresholds
from sceneit.index import ConfirmInfo

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("milestone_report", SCRIPTS / "milestone_report.py")
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)

# Fixed thresholds so the tests do not depend on the generated module.
THRESHOLDS = Thresholds(audio=0.01, landscape=0.1, portrait=0.2)
RULE = mr.evaluate.CsvRule("test", THRESHOLDS)
STRONG = 0.5   # clears every threshold above
WEAK = 0.001   # clears none


def _confirm(route):
    return ConfirmInfo(route=route, search_rank=None, refine="none",
                       a_confidence=STRONG, a_tight_inliers=1, a_query_hashes=10)


def _record(name, film="film_a", start=10.0, in_catalogue=True, distortion="clean",
            audio_film="film_a", audio_conf=WEAK, video_film="film_a", video_conf=WEAK,
            portrait=False, other_films=None, route="A", audio_ms=100.0, video_ms=50.0):
    row = ManifestRow(Path(f"data/distorted/{name}.mp4"), film, start, distortion,
                      in_catalogue, "dev")
    audio = PathResult(True, audio_film, start, audio_conf, audio_ms, speed=1.0,
                       confirm=_confirm(route), line_valid=True)
    video = PathResult(True, video_film, start, video_conf, video_ms, speed=1.0,
                       line_valid=True, other_films=other_films)
    return QueryRecord(row=row, audio=audio, video=video, portrait=portrait)


def _negative(name, start, **kwargs):
    return _record(name, film="neg_film", start=start, in_catalogue=False,
                   audio_film="film_a", video_film="film_a", **kwargs)


def test_a_false_accept_lists_both_paths_answers():
    records = [_negative("n1", 30.0, audio_conf=STRONG)]
    lines = mr.failure_lines(records, THRESHOLDS)
    assert lines[0] == "failures[2]{outcome,path,clip,true_film,audio,video,branch}:"
    assert lines[1] == ("  false_accept,audio,n1.mp4,neg_film,film_a@30.0/0.5000/valid,"
                        "film_a@30.0/0.0010/valid,audio_only")
    assert lines[2].startswith("  false_accept,fused,n1.mp4,")


def test_a_wrong_film_is_listed():
    records = [_record("p1", video_film="film_b", video_conf=STRONG)]
    lines = mr.failure_lines(records, THRESHOLDS)
    assert lines[1].startswith("  wrong_film,video,p1.mp4,film_a,")


def test_no_failures_prints_an_empty_table():
    assert mr.failure_lines([_record("p1", audio_conf=STRONG)], THRESHOLDS) == [
        "failures[0]{outcome,path,clip,true_film,audio,video,branch}:"]


def test_versions_of_one_segment_count_once_per_segment():
    records = [_negative("a1", 30.0, audio_conf=STRONG), _negative("a2", 30.0, audio_conf=STRONG),
               _negative("a3", 30.0), _negative("b1", 90.0)]
    per_clip, per_segment = mr.false_accept_counts(records, "audio", None, THRESHOLDS)
    assert per_clip == Proportion(2, 4)
    assert per_segment == Proportion(1, 2)


def test_portrait_filter_keeps_only_portrait_video():
    records = [_negative("l", 30.0, video_conf=STRONG),
               _negative("p", 90.0, portrait=True, other_films=0.1)]
    landscape = mr.false_accept_counts(records, "video", False, THRESHOLDS)
    portrait = mr.false_accept_counts(records, "video", True, THRESHOLDS)
    assert landscape == (Proportion(1, 1), Proportion(1, 1))
    assert portrait == (Proportion(0, 1), Proportion(0, 1))


def test_negative_lines_give_each_film_and_all():
    records = [_negative("a1", 30.0, audio_conf=0.004)]
    lines = mr.negative_lines(records, THRESHOLDS)
    assert lines[0] == ("negatives[8]{film,group,fa_clips,fa_clips_ci,"
                        "fa_segments,fa_segments_ci,max_score}:")
    assert lines[1].startswith("  neg_film,audio,0/1,0.000[")
    assert lines[1].endswith(",0/1,0.000[0.000-0.793],0.0040")
    assert lines[3] == "  neg_film,video_portrait,0/0,n/a,0/0,n/a,-"
    assert lines[4].startswith("  neg_film,fused,0/1,") and lines[4].endswith(",-")
    assert lines[5].startswith("  all,audio,")


def test_branches_split_positives_and_negatives():
    records = [_record("p1", audio_conf=STRONG), _negative("n1", 30.0)]
    lines = mr.branch_lines(records, THRESHOLDS)
    assert "  audio_only,1,0" in lines
    assert "  none,0,1" in lines


def test_latency_per_path_and_audio_route():
    records = [_record(str(i), route="cascade", audio_ms=float(i)) for i in range(1, 11)]
    lines = mr.latency_lines(records)
    assert lines[0] == "latency[3]{path,group,n,median_ms,p90_ms}:"
    assert lines[1] == "  audio,audio,10,5.5,9.1"
    assert lines[3] == "  audio,cascade,10,5.5,9.1"


def test_compare_puts_dev_then_this_run_per_distortion():
    dev = [_record("d1", audio_conf=STRONG)]
    test = [_record("t1")]
    lines = mr.compare_lines(dev, test, THRESHOLDS, THRESHOLDS)
    assert lines[0].startswith("recall_compare[2]{distortion,dev_audio_n,dev_audio,")
    assert lines[1].startswith("  clean,1,1.000[")
    assert ",1,0.000[0.000-0.793]," in lines[1]
    assert lines[2].startswith("  all,")


def test_report_ends_with_help():
    text = mr.format_report(Path("x_dev_queries.csv"), "dev", [_record("p1")], RULE)
    lines = text.splitlines()
    assert lines[0] == ("milestone_report: x_dev_queries.csv split=dev queries=1 "
                        "positives=1 negatives=0")
    assert lines[-2] == "help[1]:"


def test_negative_lines_group_by_a_given_key():
    records = [_negative("a1", 30.0, audio_conf=STRONG), _negative("a2", 60.0)]
    lines = mr.negative_lines(records, THRESHOLDS, key=lambda r: "group_x")
    assert lines[1].startswith("  group_x,audio,1/2,")
    assert lines[5].startswith("  all,audio,1/2,")


def test_failure_and_branch_tables_take_a_name():
    records = [_negative("n1", 30.0, audio_conf=STRONG)]
    assert mr.failure_lines(records, THRESHOLDS, name="failures_rule_off")[0].startswith(
        "failures_rule_off[2]{")
    assert mr.branch_lines(records, THRESHOLDS, name="b")[0] == (
        "b[6]{branch,positives,negatives}:")
