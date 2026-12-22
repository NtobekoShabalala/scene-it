"""scripts/negative_breakdown.py: per-film negatives and replacement tracks."""

import importlib.util
from pathlib import Path

import pytest

from sceneit import evaluate

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "negative_breakdown.py"
_spec = importlib.util.spec_from_file_location("negative_breakdown", SCRIPT)
nb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nb)

STEMS = ["Captain_Joz_-_Gaga", "Semo_-_Fireflies"]


def _result(film, confidence, eligible=True, other_films=None):
    return evaluate.PathResult(eligible=eligible, film=film, start_s=0.0,
                               confidence=confidence, latency_ms=1.0,
                               line_valid=film is not None, other_films=other_films)


def _record(name, film_id, distortion, audio, video, portrait=False):
    row = evaluate.ManifestRow(path=Path(f"data/distorted/{name}.mp4"), film_id=film_id,
                               true_start_s=30.0, distortion_type=distortion,
                               in_catalogue=False, split="dev")
    return evaluate.QueryRecord(row=row, audio=audio, video=video, portrait=portrait)


def test_track_of_matches_file_name_suffix():
    clip = Path("data/distorted/x_30.0s_crop916o+grade+resound_x85_Semo_-_Fireflies.mp4")
    assert nb.track_of(clip, STEMS) == "Semo_-_Fireflies"
    with pytest.raises(AssertionError):
        nb.track_of(Path("data/distorted/x_30.0s_clean.mp4"), STEMS)


def test_track_rows_count_resound_clips_only_and_old_ones():
    any_result = _result("f", 0.0)
    records = [
        _record("a_resound_Semo_-_Fireflies", "a", "resound", any_result, any_result),
        _record("b_crop916o+grade+resound_x9_Semo_-_Fireflies", "b", "crop916o+grade+resound",
                any_result, any_result),
        _record("c_resound_Captain_Joz_-_Gaga", "c", "resound", any_result, any_result),
        _record("d_clean", "d", "clean", any_result, any_result),
    ]
    old = {"data/distorted/a_resound_Semo_-_Fireflies.mp4"}
    assert nb.track_rows(records, STEMS, old) == [
        "  Semo_-_Fireflies,2,1",
        "  Captain_Joz_-_Gaga,1,0",
    ]


def test_film_rows_false_accept_and_max_per_orientation():
    thresholds = nb.fusion.Thresholds(audio=0.002, landscape=0.075, portrait=0.2)
    landscape, portrait = thresholds.landscape, thresholds.portrait
    records = [
        _record("l", "cam", "clean", _result("x", 0.001), _result("x", landscape / 2)),
        # portrait video is judged by other_films; max_confidence still reports confidence
        _record("p", "cam", "crop916c", _result("x", 0.0015),
                _result("x", 0.3, other_films=portrait), True),
        _record("g", "gertie", "clean", _result(None, None, eligible=False), _result("x", 0.0)),
    ]
    lines = nb.film_rows(records, thresholds)
    assert lines[0] == "  cam,audio,2,0.000[0.000-0.658],0.0015,0.0015"
    assert lines[2].startswith("  cam,video_portrait,1,1.000[")
    assert lines[2].endswith(f",0.3000,{portrait:.4f}")      # confidence, then other_films
    assert lines[3] == "  gertie,audio,0,n/a,n/a,n/a"
    assert lines[6].startswith("  all,audio,2,")
    assert len(lines) == 9


def test_split_of_reads_the_csv_name():
    assert nb._split_of(Path("reports/2026-11-29_0938_dev_queries.csv")) == "dev"
    with pytest.raises(AssertionError):
        nb._split_of(Path("reports/other.csv"))


def test_max_score_counts_an_invalid_line_as_zero():
    invalid = evaluate.PathResult(eligible=True, film="x", start_s=0.0, confidence=0.9,
                                  latency_ms=1.0, line_valid=False)
    records = [_record("i", "cam", "clean", _result("x", 0.001), invalid)]
    assert nb.highest_confidence(records, evaluate.VIDEO) == 0.9
    assert nb.highest_score(records, evaluate.VIDEO) == 0.0
