"""scripts/speed_confirm_report.py: changed clips, close calls, refine helped."""

import importlib.util
from pathlib import Path

from sceneit.evaluate import ManifestRow, PathResult, QueryRecord
from sceneit.index import ConfirmInfo

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "speed_confirm_report.py"
_spec = importlib.util.spec_from_file_location("speed_confirm_report", SCRIPT)
scr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scr)

ROW = ManifestRow(path=Path("c.mp4"), film_id="f", true_start_s=10.0, distortion_type="speed125",
                  in_catalogue=True, split="dev")


def _audio(film="f", start=10.0, speed=1.25, confidence=0.2, confirm=None):
    return PathResult(eligible=True, film=film, start_s=start, confidence=confidence,
                      latency_ms=1.0, speed=speed, confirm=confirm)


def _info(route="B", refine="kept", a=0.01, b=0.2, unrefined_start=10.5, unrefined_speed=1.244):
    return ConfirmInfo(route=route, search_rank=1 if route == "B" else None, refine=refine,
                       a_confidence=a, a_tight_inliers=10, a_query_hashes=1000, b_film="f",
                       b_start_s=10.0, b_speed=1.25, b_confidence=b, b_tight_inliers=200,
                       b_query_hashes=1280, unrefined_start_s=unrefined_start,
                       unrefined_speed=unrefined_speed, unrefined_confidence=0.1)


def test_changed_compares_film_start_and_speed_as_printed():
    assert not scr.changed(_audio(start=10.0001), _audio(start=10.0004))
    assert scr.changed(_audio(), _audio(film="g"))
    assert scr.changed(_audio(speed=1.0), _audio(speed=1.25))


def test_close_call_is_a_b_win_or_b_within_twenty_percent_of_a():
    assert scr.is_close_call(_info(route="B", a=0.5, b=0.6))
    assert scr.is_close_call(_info(route="A", a=0.5, b=0.41))
    assert not scr.is_close_call(_info(route="A", a=0.5, b=0.39))
    assert not scr.is_close_call(None)


def test_refine_helped_when_kept_and_closer_to_the_truth():
    helped = QueryRecord(row=ROW, audio=_audio(speed=1.2501, confirm=_info()), video=None,
                         portrait=None)
    assert scr.refine_helped(helped)
    not_kept = QueryRecord(row=ROW, audio=_audio(confirm=_info(refine="ran")), video=None,
                           portrait=None)
    assert not scr.refine_helped(not_kept)
    a_won = QueryRecord(row=ROW, audio=_audio(confirm=_info(route="A")), video=None, portrait=None)
    assert not scr.refine_helped(a_won)
    worse = QueryRecord(row=ROW, audio=_audio(speed=1.26, confirm=_info(unrefined_start=10.0,
                                                                         unrefined_speed=1.2501)),
                        video=None, portrait=None)
    assert not scr.refine_helped(worse)
