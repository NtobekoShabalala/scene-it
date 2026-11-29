"""scripts/portrait_wrong_film_report.py: Q1–Q5 helpers and the report shape."""

import importlib.util
import sys
from pathlib import Path

import pytest

from sceneit.evaluate import ManifestRow, PathResult, Proportion, QueryRecord

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("portrait_wrong_film_report",
                                               SCRIPTS / "portrait_wrong_film_report.py")
pw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pw)
f0c = pw.f0c

FELIX, COSMOS, OTHER = pw.PAIR[0], pw.PAIR[1], "one_week"


def _pass(film, other_films=0.5, conf=0.5, valid=True, start=10.0):
    if film is None:
        return f0c.EMPTY_LINE_PASS
    return f0c.LinePass(film, start, 1.0, conf, 10.0, 100.0, valid, 40, 0.3,
                        other_films, 0.2)


def _row(name, film, passes, outcome="correct", in_catalogue=True,
         group="video_portrait", distortion="crop916c"):
    passes = tuple(passes) + (f0c.EMPTY_LINE_PASS,) * (3 - len(passes))
    return f0c.LineRow(f"data/distorted/{name}.mp4", film, distortion, in_catalogue,
                       group, outcome, passes)


def _record(name, film, video_film=None, other_films=0.5, conf=0.5, valid=True,
            portrait=True, in_catalogue=True, audio_film=None, distortion="crop916c"):
    row = ManifestRow(Path(f"data/distorted/{name}.mp4"), film, 10.0, distortion,
                      in_catalogue, "dev")
    audio = PathResult(True, audio_film, 10.0 if audio_film else None,
                       0.0001 if audio_film else None, 1.0, line_valid=True if audio_film else None)
    video = PathResult(True, video_film, 10.0 if video_film else None,
                       conf if video_film else None, 1.0, line_valid=valid if video_film else None,
                       other_films=other_films if video_film else None)
    return QueryRecord(row=row, audio=audio, video=video, portrait=portrait)


# -- formatting --------------------------------------------------------------


def test_num_handles_none_and_infinity():
    assert pw.num(None) == "n/a"
    assert pw.num(float("inf")) == "inf"
    assert pw.num(0.12345) == "0.1235"


def test_distribution_of_empty_is_explicit_n_zero():
    assert pw.distribution([]).cells() == "0,n/a,n/a,n/a"
    assert pw.distribution([3.0, 1.0, 2.0]) == pw.Distribution(3, 1.0, 2.0, 3.0)


def test_empty_table_says_none():
    assert pw.table("t", "a,b", []) == ["t[0]{a,b}:", "  (none)"]


def test_bool_text():
    assert [pw.bool_text(v) for v in (True, False, None)] == ["true", "false", "n/a"]


# -- Q1 ----------------------------------------------------------------------


def test_p0_identity_counts_same_and_different_clips():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.5)]), _row("b", FELIX, [_pass(FELIX, 0.5)])]
    records = [_record("a", FELIX, FELIX, other_films=0.5),
               _record("b", FELIX, FELIX, other_films=0.4)]
    identity, differences = pw.p0_identity(rows, records)
    assert identity == {"video_portrait": Proportion(1, 2)}
    assert differences == ["b"]


def test_p0_identity_ignores_audio_rows_and_matches_no_film():
    rows = [_row("a", FELIX, [_pass(None)]), _row("a", FELIX, [_pass(FELIX)], group="audio")]
    identity, _ = pw.p0_identity(rows, [_record("a", FELIX, None)])
    assert identity == {"video_portrait": Proportion(1, 1)}


def test_p0_identity_rejects_a_clip_missing_from_the_queries():
    with pytest.raises(AssertionError):
        pw.p0_identity([_row("a", FELIX, [_pass(FELIX)])], [])


def test_uncovered_clips_by_film_and_orientation():
    rows = [_row("a", FELIX, [_pass(FELIX)])]
    records = [_record("a", FELIX, FELIX), _record("b", "neg", OTHER, portrait=False),
               _record("c", "neg", OTHER, portrait=None)]
    assert pw.uncovered_clips(rows, records) == {("neg", "landscape"): ["b"]}


# -- samples -----------------------------------------------------------------


def test_p0_kind_needs_a_valid_line_for_correct():
    assert pw.p0_kind(_row("a", FELIX, [_pass(FELIX)])) == pw.CORRECT
    assert pw.p0_kind(_row("a", FELIX, [_pass(FELIX, valid=False)])) == pw.OTHER_P0
    assert pw.p0_kind(_row("a", FELIX, [_pass(COSMOS)], outcome="wrong_film")) == pw.WRONG_FILM
    assert pw.p0_kind(_row("a", FELIX, [_pass(FELIX)], outcome="wrong_place")) == pw.WRONG_PLACE
    assert pw.p0_kind(_row("a", "neg", [_pass(FELIX)], "negative", False)) == pw.NEGATIVE


def test_portrait_samples_label_each_pass_and_set_margins():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.6), _pass(COSMOS, 0.2), _pass(OTHER, 0.0)]),
            _row("b", FELIX, [_pass(FELIX)], group="video_landscape")]
    samples = pw.portrait_samples(rows)
    assert [s.kind for s in samples] == [pw.CORRECT, pw.RUNNER_P1, pw.RUNNER_P2]
    assert samples[0].margin == pytest.approx(3.0)
    assert samples[1].margin == float("inf")   # runner-up over a zero P2
    assert samples[2].margin is None


def test_negatives_get_no_runner_up_samples():
    rows = [_row("n", "neg", [_pass(FELIX, 0.1), _pass(COSMOS, 0.05)], "negative", False)]
    assert [s.kind for s in pw.portrait_samples(rows)] == [pw.NEGATIVE]


def test_judged_other_films_is_zero_for_an_invalid_line():
    assert pw.judged(_pass(COSMOS, 0.9, valid=False)) == 0.0


def test_top_by_value_highest_first_ties_by_clip():
    rows = [_row(n, FELIX, [_pass(FELIX, v)]) for n, v in (("b", 0.5), ("a", 0.5), ("c", 0.9))]
    top = pw.top_by_value(pw.portrait_samples(rows), k=2)
    assert [s.clip for s in top] == ["c", "a"]


def test_at_or_above_counts_ties_as_above():
    assert pw.at_or_above([0.225, 0.2, 0.3], 0.225) == Proportion(2, 3)


def test_grouped_by_film_pair():
    rows = [_row("a", FELIX, [_pass(FELIX), _pass(COSMOS)])]
    groups = pw.grouped(pw.of_kind(pw.portrait_samples(rows), pw.RUNNER_P1), pw.pair_key)
    assert list(groups) == [f"{FELIX}->{COSMOS}"]


def test_portrait_negatives_use_the_judged_score():
    records = [_record("n", "neg", OTHER, other_films=0.1, in_catalogue=False),
               _record("m", "neg", OTHER, other_films=0.3, valid=False, in_catalogue=False),
               _record("p", FELIX, FELIX)]
    values = [v for _, _, _, v in pw.portrait_negatives(records)]
    assert values == [pytest.approx(0.1), 0.0]


# -- Q3 ----------------------------------------------------------------------


def test_video_only_portrait_takes_positives_without_audio_support():
    records = [_record("v", FELIX, FELIX, other_films=0.5),
               _record("both", FELIX, FELIX, other_films=0.5, audio_film=FELIX),
               _record("weak", FELIX, FELIX, other_films=0.1),
               _record("land", FELIX, FELIX, conf=0.9, portrait=False)]
    # 'both' has audio below threshold (0.0001), so it is video only too.
    names = [r.row.path.stem for r in pw.video_only_portrait(records)]
    assert names == ["v", "both"]


# -- Q4 ----------------------------------------------------------------------


def _q4_samples():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.6), _pass(COSMOS, 0.1), _pass(OTHER, 0.05)]),
            _row("b", COSMOS, [_pass(COSMOS, 0.3), _pass(FELIX, 0.15)])]
    return pw.portrait_samples(rows)


def test_separability_kept_at_margin_times_highest_wrong():
    s = pw.separability(_q4_samples(), "other_films", positives=2)
    assert (s.lowest_correct, s.highest_wrong) == (0.3, 0.15)
    assert s.threshold == pytest.approx(0.225)
    assert s.gap == pytest.approx(0.15)
    assert s.kept == Proportion(2, 2)


def test_separability_with_no_wrong_samples_keeps_everything():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.6)])]
    s = pw.separability(pw.portrait_samples(rows), "other_films", positives=1)
    assert s.highest_wrong is None and s.gap is None and s.kept == Proportion(1, 1)


def test_near_miss_is_p1_over_p0_closest_first():
    races = pw.near_miss(_q4_samples())
    assert [(s.clip, r) for s, r in races] == [("b", pytest.approx(0.5)),
                                               ("a", pytest.approx(1 / 6))]


def test_near_miss_without_a_runner_up_is_zero():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.6)])]
    assert pw.near_miss(pw.portrait_samples(rows))[0][1] == 0.0


# -- Q5 ----------------------------------------------------------------------


def test_f0c_pair_cases_any_rank_any_group():
    rows = [_row("a", FELIX, [_pass(FELIX), _pass(OTHER), _pass(COSMOS)]),
            _row("b", COSMOS, [_pass(FELIX)], group="audio"),
            _row("c", OTHER, [_pass(FELIX)])]
    found = [(pw.clip_name(r.path), name) for r, name, _ in pw.f0c_pair_cases(rows)]
    assert found == [("a", "P2"), ("b", "P0")]


def test_query_pair_cases_each_path():
    records = [_record("a", FELIX, COSMOS, audio_film=COSMOS), _record("b", OTHER, FELIX)]
    assert [(r.row.path.stem, p) for r, p in pw.query_pair_cases(records)] == [
        ("a", "audio"), ("a", "video")]


def test_frame_script_clips_are_video_and_dev_only():
    rows = [_row("a", FELIX, [_pass(COSMOS)]), _row("b", FELIX, [_pass(COSMOS)], group="audio")]
    cases = pw.f0c_pair_cases(rows)
    assert pw.frame_script_clips(cases, {"data/distorted/a.mp4"}) == ["a"]
    with pytest.raises(AssertionError):
        pw.frame_script_clips(cases, set())


# -- report and CLI ----------------------------------------------------------


def test_format_report_shape():
    rows = [_row("a", FELIX, [_pass(FELIX, 0.6), _pass(COSMOS, 0.1), _pass(OTHER, 0.05)])]
    records = [_record("a", FELIX, FELIX, other_films=0.6),
               _record("n", "neg", OTHER, other_films=0.1, in_catalogue=False)]
    text = pw.format_report(Path("q.csv"), Path("f.csv"), rows, records)
    lines = text.splitlines()
    assert lines[0] == "portrait_diagnosis: split=dev queries=2 f0c_rows=1"
    for head in ("q1_identical: 1/1", "f0c_valid: true", "q2_other_films[8]",
                 "q3_video_only_portrait_positives: 1 of 1", "q4_separability[6]",
                 "q4_near_miss_top10[1]", "q5_f0c_cases[1]", "candidate_safeguards[6]",
                 "caution: dev's highest wrong", "help[1]:"):
        assert any(line.startswith(head) for line in lines), head
    assert "wrong_film_p0,0,n/a,n/a,n/a,0,0" in text   # empty kind is explicit
    assert lines[-1].startswith("  Run `scripts/portrait_wrong_film_report.py")


def test_main_refuses_test_split_files(capsys):
    code = pw.main(["--queries-csv", "reports/x_test_queries.csv", "--f0c-csv", "f.csv"])
    out = capsys.readouterr().out
    assert code == 1
    assert out.startswith("error: ") and "help[1]:" in out


def test_main_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as stop:
        pw.main(["--queries-csv", "q.csv", "--f0c-csv", "f.csv", "--bogus"])
    assert stop.value.code == 2


def test_main_missing_file_is_an_error(tmp_path, capsys):
    code = pw.main(["--queries-csv", str(tmp_path / "none.csv"),
                    "--f0c-csv", str(tmp_path / "f.csv"),
                    "--manifest", str(tmp_path / "manifest.csv")])
    assert code == 1
    assert capsys.readouterr().out.startswith("error: ")
