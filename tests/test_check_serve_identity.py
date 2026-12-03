"""scripts/check_serve_identity.py: the seeded draw and the comparison."""

import importlib.util
from pathlib import Path

import pytest

from sceneit import ingest, query, serve
from sceneit.manifest import ManifestRow

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_serve_identity.py"
_spec = importlib.util.spec_from_file_location("check_serve_identity", _SCRIPT)
csi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(csi)

DISTORTIONS = ("clean", "grade", "resound", "speed125", "crop916c", "crop916o")
FILM = "one_week"


def _row(n, distortion, in_catalogue=True, split="dev"):
    kind = "" if in_catalogue else "neg_"
    return ManifestRow(Path(f"{kind}c{n:02d}_{distortion}.mp4"), FILM, 10.0, distortion,
                       in_catalogue, split)


ROWS = [_row(n, d, c) for n in range(4) for d in DISTORTIONS for c in (True, False)]


def test_the_draw_is_one_negative_and_positives_of_distinct_distortions():
    picked = csi.draw(ROWS, csi.CLIP_COUNT, 1234)
    positives = [row for row in picked if row.in_catalogue]
    assert len(picked) == csi.CLIP_COUNT == 5
    assert sum(not row.in_catalogue for row in picked) == csi.NEGATIVE_COUNT == 1
    assert len({row.distortion_type for row in positives}) == len(positives) == 4
    assert picked == sorted(picked, key=lambda row: row.path.as_posix())


def test_the_draw_depends_only_on_the_seed():
    assert csi.draw(ROWS, 5, 1234) == csi.draw(list(reversed(ROWS)), 5, 1234)
    assert any(csi.draw(ROWS, 5, 1234) != csi.draw(ROWS, 5, seed) for seed in range(1, 6))


def test_the_draw_refuses_anything_but_dev():
    with pytest.raises(AssertionError, match="dev clips only"):
        csi.draw(ROWS + [_row(9, "clean", split="test")], 5, 1234)


def test_the_draw_fails_loudly_when_the_rule_cannot_be_met():
    with pytest.raises(AssertionError, match="only 2 clips"):
        csi.draw([_row(0, "clean"), _row(1, "clean"), _row(2, "clean", False)], 5, 1234)


ANSWER = {"clip": {"duration_s": 10.0, "portrait": False, "has_audio": True},
          "fused": {"film_id": FILM, "branch": "agree"},
          "audio": {"film_id": FILM}, "video": {"film_id": None}}
STAGES = [(serve.EVENT_STAGE, {"stage": stage, "elapsed_ms": float(i)})
          for i, stage in enumerate((query.STAGE_READING, query.STAGE_SOUND,
                                     query.STAGE_PICTURE, query.STAGE_DECISION))]
TITLED = {**ANSWER, serve.TITLES_KEY: {FILM: ingest.FILM_TITLES[FILM]}}


def test_identical_events_have_no_problems():
    assert csi.problems([*STAGES, (serve.EVENT_ANSWER, TITLED)], ANSWER) == []


def test_identical_errors_have_no_problems():
    error = query.error_to_dict(query.TOO_SHORT, "short")
    assert csi.problems([STAGES[0], (serve.EVENT_ERROR, error)], error) == []


@pytest.mark.parametrize("events, printed, problem", [
    ([*STAGES, (serve.EVENT_ANSWER, TITLED)], {**ANSWER, "clip": {}}, "data differs"),
    ([*STAGES, (serve.EVENT_ANSWER, {**ANSWER, serve.TITLES_KEY: {}})], ANSWER, "titles"),
    ([*STAGES[::-1], (serve.EVENT_ANSWER, TITLED)], ANSWER, "stages out of order"),
    ([*STAGES[:-1], (serve.EVENT_ANSWER, TITLED)], ANSWER, "without the decision stage"),
    ([*STAGES], ANSWER, "last event is stage"),
    ([], ANSWER, "no events"),
])
def test_differences_are_named(events, printed, problem):
    assert any(problem in found for found in csi.problems(events, printed))


def test_report_shape():
    row = _row(0, "clean")
    report = csi.format_report("http://127.0.0.1:8765", 1234,
                               [(row, "agree", []), (row, "none", ["titles {}"])])
    assert report.splitlines() == [
        "url: http://127.0.0.1:8765", "seed: 1234", "identical: 1/2",
        "clips[2]{clip,in_catalogue,distortion,branch,same}:",
        "  c00_clean.mp4,true,clean,agree,yes",
        "  c00_clean.mp4,true,clean,none,NO: titles {}",
        "help[1]:", "  Run `sceneit query <clip> --json`"]
