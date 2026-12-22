"""scripts/check_multiscene_rule.py: MS-1's rule against the matcher, clip by clip."""

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from sceneit import evaluate, fusion
from sceneit.scenes import SceneLine

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports its sibling scripts
_spec = importlib.util.spec_from_file_location("check_multiscene_rule",
                                               SCRIPTS / "check_multiscene_rule.py")
cm = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = cm       # dataclasses look their module up
_spec.loader.exec_module(cm)

T = fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2)
A = cm.Verdict("film_a", 10.0, False)


def _record(*lines):
    row = evaluate.ManifestRow(Path("data/multiscene/x.mp4"), "film_a", 10.0, "x", True, "dev")
    video = evaluate.PathResult(True, "film_a", 10.0, 0.5, 1.0, speed=1.0, line_valid=True,
                                lines=lines)
    return evaluate.QueryRecord(row, evaluate.PathResult(True, None, None, 0.0, 1.0), video,
                                portrait=False)


def test_the_live_verdict_keeps_the_start_the_answer_hides():
    one = SceneLine("film_a", 10.0, 1.0, 10, 0.5, 0.0, 4.0)
    two = SceneLine("film_a", 300.0, 1.0, 5, 0.1, 6.0, 9.0)
    assert cm.live_verdict(_record(one), T) == A
    assert cm.live_verdict(_record(one, two), T) == replace(A, several=True)
    assert evaluate.fused_answer(_record(one, two), T).start_s is None


@pytest.mark.parametrize("start,same", [(10.0005, True), (10.002, False), (None, False)])
def test_starts_are_the_same_within_a_millisecond(start, same):
    assert cm.same_start(A, replace(A, start_s=start)) is same
    assert cm.same_start(replace(A, start_s=None), replace(A, start_s=None))


def test_a_missing_record_stops_the_comparison():
    with pytest.raises(AssertionError, match="0 records for 1 clips"):
        cm.compare([object()], [], T)
