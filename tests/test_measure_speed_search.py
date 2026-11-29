"""scripts/measure_speed_search.py: truth rank, votes-per-hash ranking, CSV row."""

import importlib.util
import sys
from pathlib import Path

import pytest

from sceneit.speed_search import SpeedCandidate

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))   # the script imports measure_speed_rescale
_spec = importlib.util.spec_from_file_location("measure_speed_search", SCRIPTS / "measure_speed_search.py")
mss = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mss)

STEP_PCT = 0.5


def _cand(k, film, score, hashes=100):
    return SpeedCandidate(speed=(1 + STEP_PCT / 100) ** k, k=k, hashes=hashes, score=score,
                          film_id=film, start_s=0.0 if film else None)


def test_truth_is_true_film_within_one_grid_step():
    one_up = _cand(1, "a", 5)
    assert mss.is_truth(one_up, "a", 1.0, STEP_PCT)
    assert not mss.is_truth(_cand(2, "a", 5), "a", 1.0, STEP_PCT)
    assert not mss.is_truth(one_up, "b", 1.0, STEP_PCT)
    assert mss.is_truth(_cand(-1, "a", 5), "a", 1.0, STEP_PCT)


def test_rank_of_truth_respects_the_limit():
    cands = [_cand(40, "b", 9), _cand(0, "a", 8), _cand(2, "a", 1)]
    assert mss.rank_of_truth(cands, "a", 1.0, STEP_PCT) == 2
    assert mss.rank_of_truth(cands, "a", 1.0, STEP_PCT, limit=1) is None
    assert mss.rank_of_truth(cands, None, 1.0, STEP_PCT) is None   # negatives never rank


def test_votes_per_hash_ranking_divides_by_the_speed_hash_count():
    cands = [_cand(0, "a", 10, hashes=100), _cand(5, "a", 8, hashes=40), _cand(3, None, 0, hashes=0)]
    order = [c.k for c in mss.by_votes_per_hash(cands)]
    assert order == [5, 0, 3]


def test_clip_csv_row_matches_the_header():
    cand = _cand(0, "a", 3)
    record = {"path": "p.mp4", "film_id": "a", "distortion_type": "clean", "in_catalogue": True,
              "true_speed": 1.0, "rank_top5": 1, "rank_all": 1, "rank_norm_top5": None,
              "top": [cand], "query_hashes": 50, "lookups": 120, "hash_entries": 300,
              "search_ms": 12.0, "stage_ms": {s: 1.0 for s in mss.STAGES},
              "lookup_batched_ms": 2.0, "lookup_per_hash_ms": 3.0}
    row = mss.clip_csv_row(record)
    assert len(row) == len(mss.clip_header())
    assert row[mss.clip_header().index("rank_norm_top5")] == ""
    assert row[mss.clip_header().index("top2_speed")] == ""


@pytest.mark.parametrize("kind,part,expected", [
    ("crop916o+grade+resound", "resound", True), ("resound", "resound", True),
    ("speed125p", "speed125", False)])
def test_group_membership_uses_whole_stack_parts(kind, part, expected):
    assert mss.is_in_group(kind, part) is expected
