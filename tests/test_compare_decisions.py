"""scripts/compare_decisions.py: per-clip decisions, value changes and cascade counts."""

import importlib.util
import sys
from pathlib import Path

from sceneit import fusion
from sceneit.evaluate import CsvRule, ManifestRow, PathResult, QueryRecord
from sceneit.index import ConfirmInfo

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("compare_decisions",
                                               SCRIPTS / "compare_decisions.py")
cd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cd)

STRONG = 0.3      # far above the audio threshold
WEAK = 0.0001     # far below it
RULE = CsvRule("test", fusion.Thresholds(audio=0.002, landscape=0.1, portrait=0.2))


def _info(route):
    return ConfirmInfo(route=route, search_rank=None, refine="none",
                       a_confidence=STRONG, a_tight_inliers=1, a_query_hashes=10)


def _record(name, confidence=STRONG, start=10.0, route="A", latency=100.0,
            distortion="clean"):
    row = ManifestRow(Path(f"data/distorted/{name}.mp4"), "film_a", 10.0, distortion, True, "dev")
    audio = PathResult(True, "film_a", start, confidence, latency, speed=1.0,
                       confirm=_info(route), line_valid=True)
    video = PathResult(True, None, None, 0.0, 50.0)
    return QueryRecord(row=row, audio=audio, video=video, portrait=False)


def _report(before, after):
    return cd.format_report(Path("b.csv"), Path("a.csv"), before, after,
                            (RULE, RULE)).splitlines()


def test_identical_runs_report_no_differences():
    runs = [_record("x"), _record("y", distortion="speed125")]
    lines = _report(runs, runs)
    assert "identical_decisions: 2/2" in lines
    assert "decision_differences[0]{clip,path,before,after}:" in lines
    assert "changes_outside_cascade: 0" in lines
    assert lines[-2:] == ["help[1]:", "  Run `sceneit evaluate --split dev --seed 1234`"]


def test_a_lost_accept_is_a_decision_difference():
    lines = _report([_record("x")], [_record("x", confidence=WEAK)])
    assert "identical_decisions: 0/1" in lines
    assert "decision_differences[2]{clip,path,before,after}:" in lines
    assert "  x.mp4,audio,located/film_a,miss/-" in lines
    assert "  x.mp4,fused,located/film_a/audio_only,miss/-/none" in lines


def test_a_cascaded_value_change_is_listed_but_keeps_the_decision():
    before = [_record("x", confidence=0.31, start=10.002, route="B")]
    after = [_record("x", confidence=0.30, start=10.001, route="cascade")]
    lines = _report(before, after)
    assert "identical_decisions: 1/1" in lines
    assert "changes_outside_cascade: 0" in lines
    assert "  x.mp4,clean,B,cascade,10.002/10.001,1.00000/1.00000,0.310000/0.300000" in lines


def test_a_change_outside_the_cascade_is_counted():
    lines = _report([_record("x", start=10.0)], [_record("x", start=10.5, route="A")])
    assert "changes_outside_cascade: 1" in lines


def test_cascade_counts_per_distortion_and_all():
    after = [_record("x", route="cascade"), _record("y", route="A"),
             _record("z", route="cascade", distortion="speed125")]
    assert cd.cascade_counts(after) == [("clean", 2, 1), ("speed125", 1, 1), ("all", 3, 2)]


def test_latency_median_and_p90():
    before = [_record(str(i), latency=float(i)) for i in range(1, 11)]
    n, median, p90 = cd.latency_stats(before, "audio")
    assert (n, median) == (10, 5.5) and abs(p90 - 9.1) < 1e-9


def test_clip_sets_must_match():
    try:
        cd.paired([_record("x")], [_record("y")])
    except AssertionError as error:
        assert "only one CSV" in str(error)
    else:
        raise AssertionError("expected a mismatch")


def test_each_run_is_judged_by_its_own_thresholds():
    """The same audio score clears the threshold before and not the one after."""
    strict = CsvRule("strict", fusion.Thresholds(audio=0.9, landscape=0.1, portrait=0.2))
    runs = [_record("x")]
    lines = cd.format_report(Path("b.csv"), Path("a.csv"), runs, runs, (RULE, strict)).splitlines()
    assert "identical_decisions: 0/1" in lines
    assert "after_judged_by: strict, portrait threshold 0.2" in lines
    row, = [x for x in lines if x.startswith("  audio,clean,")]
    assert row.startswith("  audio,clean,1/1=1.000[0.207-1.000],0/1=0.000[0.000-0.793],")
