"""scripts/dump_decisions.py: per-clip decisions and the untested-audio table."""

import importlib.util
import sys
from pathlib import Path

from sceneit import fusion
from sceneit.evaluate import CsvRule, ManifestRow, PathResult, QueryRecord

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("dump_decisions", SCRIPTS / "dump_decisions.py")
dd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dd)

T = CsvRule("test", fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2))


def _record(name, audio_eligible=True, audio_film="film_a", audio_score=0.5):
    row = ManifestRow(Path(f"data/distorted/{name}.mp4"), "film_a", 10.0, "resound", True, "dev")
    audio = PathResult(audio_eligible, audio_film, 10.0 if audio_film else None, audio_score,
                       100.0, line_valid=True if audio_film else None)
    video = PathResult(True, "film_a", 10.2, 0.5, 50.0, line_valid=True)
    return QueryRecord(row=row, audio=audio, video=video, portrait=False)


def _lines(records):
    return dd.format_report(Path("q.csv"), records, T).splitlines()


def test_decisions_are_sorted_with_every_path_and_the_fused_start():
    lines = _lines([_record("b"), _record("a", audio_score=0.001)])
    start = lines.index("decisions[2]{clip,audio,video,fused,fused_start_s}:")
    assert lines[start + 1:start + 3] == [
        "  a.mp4,miss/-,located/film_a,located/film_a/video_only,10.200",
        "  b.mp4,located/film_a,located/film_a,located/film_a/agree,10.000",
    ]


def test_untested_audio_lists_only_excluded_clips_that_named_a_film():
    lines = _lines([
        _record("tested"),
        _record("silent", audio_eligible=False, audio_film=None, audio_score=None),
        _record("music", audio_eligible=False, audio_film="film_b", audio_score=0.0004),
    ])
    start = lines.index("untested_audio[1]{clip,film,score,line_valid}:")
    assert lines[start + 1] == "  music.mp4,film_b,0.000400,True"


def test_no_records_is_explicit():
    lines = _lines([])
    assert "untested_audio[0]{clip,film,score,line_valid}:" in lines
    assert "decisions[0]{clip,audio,video,fused,fused_start_s}:" in lines
    assert lines[-2] == "help[1]:"


def test_a_missing_csv_is_an_error_on_stdout(tmp_path, capsys):
    manifest = tmp_path / "manifest.csv"
    from sceneit.evaluate import MANIFEST_COLUMNS
    manifest.write_text(",".join(MANIFEST_COLUMNS) + "\n")
    code = dd.main([str(tmp_path / "none.csv"), "--manifest", str(manifest)])
    out = capsys.readouterr().out
    assert code == 1 and out.startswith("error: ") and "help[1]:" in out


def test_without_film_images_judges_a_held_still_portrait_answer_as_before_experiment_7():
    row = ManifestRow(Path("data/distorted/p.mp4"), "film_a", 10.0, "crop916o", True, "dev")
    silent = PathResult(False, None, None, None, 100.0)
    video = PathResult(True, "film_a", 10.2, 0.5, 50.0, line_valid=True, other_films=0.9,
                       film_images=1)
    record = QueryRecord(row=row, audio=silent, video=video, portrait=True)
    on = dd.format_report(Path("q.csv"), [record], T).splitlines()
    off = dd.format_report(Path("q.csv"), [record], T, rule_off=True).splitlines()
    assert off[0] == "queries_csv: q.csv (film images ignored)"
    assert "  p.mp4,ineligible/-,miss/-,miss/-/none,-" in on
    assert "  p.mp4,ineligible/-,located/film_a,located/film_a/video_only,10.200" in off
