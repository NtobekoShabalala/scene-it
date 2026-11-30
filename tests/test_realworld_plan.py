"""scripts/realworld_plan.py: free spans, seeded placement, the plan file."""

import importlib.util
import sys
from collections import Counter

import pytest

from sceneit import ingest, voting
from import_ban import SCRIPTS, assert_never_reaches_matcher

_spec = importlib.util.spec_from_file_location("realworld_plan", SCRIPTS / "realworld_plan.py")
rp = importlib.util.module_from_spec(_spec)
sys.modules["realworld_plan"] = rp
_spec.loader.exec_module(rp)

SEED = 1234
# Free spans shaped like the real films: wide, narrow and Skeleton-Dance-like.
SPANS = {film: [(100.0 * i, 100.0 * i + 40.0) for i in range(1, 11)] for film in rp.GROUP_OF}
SPANS["big_buck_bunny"] = [(47.0 * i, 47.0 * i + 17.1) for i in range(1, 11)]
SPANS["the_skeleton_dance"] = [(29.03 * i, 29.03 * i + 11.03) for i in range(1, 10)] + [(305.3, 322.0)]
HAS_AUDIO = {film: film != "the_immigrant" for film in rp.GROUP_OF}


@pytest.fixture(scope="module")
def plan():
    return rp.build_plan(SPANS, HAS_AUDIO, SEED)


def test_never_reaches_the_matcher():
    assert_never_reaches_matcher("realworld_plan.py")


def test_longest_clip_is_the_matchers_limit():
    assert rp.LONG_LENGTH_S[1] == voting.MAX_CLIP_S


# --- free spans ---


def test_free_spans_widen_each_segment_on_both_sides():
    assert rp.free_spans([100.0], 200.0, 10.0) == [(30.0, 90.0), (120.0, 200.0)]


def test_free_spans_merge_touching_exclusions_and_take_any_order():
    assert rp.free_spans([120.0, 100.0], 200.0, 10.0) == [(30.0, 90.0), (140.0, 200.0)]


def test_free_spans_smaller_margin_opens_the_skeleton_dance():
    starts = [30.0, 59.032, 88.064]
    assert rp.free_spans(starts, 108.0, 10.0) == []
    spans = rp.free_spans(starts, 108.0, 4.0)
    assert spans == [pytest.approx((44.0, 55.032)), pytest.approx((73.032, 84.064)),
                     pytest.approx((102.064, 108.0))]


def test_free_spans_opening_only_when_asked():
    assert rp.free_spans([30.0], 45.0, 10.0) == []
    assert rp.free_spans([30.0], 45.0, 10.0, opening_s=0.0) == [(0.0, 20.0)]


def test_free_spans_never_pass_the_end():
    assert rp.free_spans([100.0], 80.0, 10.0) == [(30.0, 80.0)]
    assert rp.free_spans([], 20.0, 10.0) == []


def test_film_margin_exception_is_one_film_only():
    assert rp.FILM_MARGIN_S == {"the_skeleton_dance": 4.0}
    starts = {"the_skeleton_dance": [100.0], "one_week": [100.0]}
    assert rp.film_free_spans("the_skeleton_dance", starts, 331.0)[0] == (30.0, 96.0)
    assert rp.film_free_spans("one_week", starts, 331.0)[0] == (30.0, 90.0)


def test_film_end_is_the_earliest_limit():
    assert rp.film_end_s("one_week", 1336.76) == 1332.0        # closing card
    assert rp.film_end_s("big_buck_bunny", 634.6) == 494.0     # story_end
    assert rp.film_end_s("one_week", 1000.0) == 1000.0         # the file


def test_story_end_of_catalogue_films_is_untouched():
    for film in ("felix_busts_a_bubble", "one_week", "the_immigrant", "the_skeleton_dance"):
        assert rp.story_end(film, 5000.0) == 5000.0


def test_subtract_and_inside():
    assert rp.subtract_span([(0.0, 10.0), (20.0, 30.0)], (4.0, 6.0)) == [
        (0.0, 4.0), (6.0, 10.0), (20.0, 30.0)]
    assert rp.subtract_span([(0.0, 10.0)], (0.0, 10.0)) == []
    assert rp.inside_a_span([(0.0, 10.0)], 0.0, 10.0)
    assert not rp.inside_a_span([(0.0, 10.0), (10.5, 20.0)], 9.0, 11.0)


# --- seeded choices ---


def test_silent_source_turns_original_into_none_only():
    for recipe, spec in rp.RECIPES.items():
        want = "none" if spec.audio == "original" else spec.audio
        assert rp.planned_audio(recipe, False) == want
        assert rp.planned_audio(recipe, True) == spec.audio


def test_every_felix_episode_gets_two_clips_or_more_for_any_seed():
    for seed in range(50):
        counts = Counter(rp.assign_files("felix_cat", seed).values())
        assert set(counts) == set(rp.NEGATIVE_GROUPS["felix_cat"])
        assert min(counts.values()) >= 2 and sum(counts.values()) == len(rp.RECIPES)


def test_place_stays_inside_and_fits_exactly_tight_spans():
    rng = rp.clip_rng("x", SEED, "R6")
    for _ in range(100):
        start = rp.place(rng, [(0.0, 11.03), (50.0, 61.03)], 10.0)
        assert rp.inside_a_span([(0.5, 10.53), (50.5, 60.53)], start, start + 10.0)
    with pytest.raises(rp.PlanError):
        rp.place(rng, [(0.0, 10.9)], 10.0)


def test_draw_length_is_bounded_by_range_and_room():
    rng = rp.clip_rng("x", SEED, "R1")
    values = [rp.draw_length(rng, (8.0, 20.0), 10.0) for _ in range(200)]
    assert min(values) >= 8.0 and max(values) <= 10.0
    with pytest.raises(rp.PlanError):
        rp.draw_length(rng, (8.0, 20.0), 7.9)


def test_long_rows_need_room():
    files = {("one_week", r): "one_week" for r in rp.RECIPES}
    with pytest.raises(rp.PlanError):
        rp.choose_long_rows(files, {"one_week": [(0.0, 20.0)]}, SEED)
    picked = rp.choose_long_rows(files, {"one_week": [(0.0, 21.0)]}, SEED)
    assert len(picked) == 4 and {r for _, r in picked} <= {"R1", "R3", "R4", "R5", "R7"}


# --- the plan ---


def test_plan_has_one_clip_per_group_and_recipe(plan):
    assert len(plan) == 72
    counts = Counter((rp.GROUP_OF[r.film_id], r.recipe) for r in plan)
    assert len(counts) == 72 and set(counts.values()) == {1}


def test_negatives_are_not_in_the_catalogue(plan):
    catalogue = {film.film_id for film in ingest.CATALOGUE}
    for film in (f for group in rp.NEGATIVE_GROUPS.values() for f in group):
        assert film not in catalogue
    assert sum(not r.in_catalogue for r in plan) == 16


def test_plan_lengths_and_speeds_fit_the_spec(plan):
    for row in plan:
        if row.recipe == "R6":
            assert row.speed in (0.8, 0.9, 1.1, 1.5) and row.source_span_s == 10.0
            assert row.target_length_s * row.speed == pytest.approx(10.0, abs=0.01)
            continue
        assert row.speed == 1.0 and row.source_span_s == row.target_length_s
        low, high = (3.0, 5.0) if row.recipe == "R8" else (8.0, 30.0)
        assert low <= row.target_length_s <= high
    long_rows = [r for r in plan if r.target_length_s > 20.0]
    assert 1 <= len(long_rows) <= 4
    assert sum(r.target_length_s >= 20.0 for r in plan) >= 4
    assert all(r.recipe in ("R1", "R3", "R4", "R5", "R7") for r in long_rows)


def test_starts_lie_in_free_spans_and_never_overlap(plan):
    for film in rp.GROUP_OF:
        spans = sorted((r.true_start_seconds, r.true_start_seconds + r.source_span_s)
                       for r in plan if r.film_id == film and r.true_start_seconds is not None)
        assert all(rp.inside_a_span(SPANS[film], a, b) for a, b in spans)
        assert all(a[1] < b[0] for a, b in zip(spans, spans[1:]))


def test_only_r2_and_r8_are_left_to_the_user(plan):
    assert {r.recipe for r in plan if r.true_start_seconds is None} == {"R2", "R8"}
    assert all(r.content == "" for r in plan)


def test_silent_film_rows(plan):
    audio = {r.recipe: r.audio for r in plan if r.film_id == "the_immigrant"}
    assert audio == {"R1": "none", "R2": "muted", "R3": "replaced", "R4": "none",
                     "R5": "replaced", "R6": "none", "R7": "none", "R8": "muted"}
    assert sum(r.audio == "none" for r in plan) == 4


def test_plan_depends_on_the_seed_only(plan):
    assert rp.build_plan(SPANS, HAS_AUDIO, SEED) == plan
    assert rp.build_plan(SPANS, HAS_AUDIO, SEED + 1) != plan


def test_impossible_fit_is_named(plan):
    with pytest.raises(rp.PlanError, match="one_week"):
        rp.build_plan(SPANS | {"one_week": [(30.0, 45.0)]}, HAS_AUDIO, SEED)


def test_plan_file_round_trip(plan, tmp_path):
    path = tmp_path / "new" / "plan.csv"
    rp.write_plan(plan, path)
    assert rp.load_plan(path) == plan
    path.write_text("a,b\n")
    with pytest.raises(AssertionError):
        rp.load_plan(path)


# --- the command ---


@pytest.fixture
def fake_films(monkeypatch):
    monkeypatch.setattr(rp, "segment_starts_by_film", lambda: {})
    monkeypatch.setattr(rp, "raw_film_path", lambda film: film)
    monkeypatch.setattr(rp, "film_duration", lambda path: 400.0)
    monkeypatch.setattr(rp.media, "has_audio", lambda path: True)


def test_existing_plan_is_kept_without_rebuild(fake_films, tmp_path, capsys):
    path = tmp_path / "plan.csv"
    path.write_text("mine")
    assert rp.main(["--plan", str(path)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("error: ") and "already exists" in out and "help[1]:" in out
    assert path.read_text() == "mine"
    assert rp.main(["--plan", str(path), "--rebuild"]) == 0
    assert len(rp.load_plan(path)) == 72


def test_summary_shape(fake_films, tmp_path, capsys):
    assert rp.main(["--plan", str(tmp_path / "plan.csv")]) == 0
    out = capsys.readouterr().out
    for text in ("free[11]{film_id,free_s,spans,longest_s}:", "rows[11]{film_id,n,recipes}:",
                 "long_rows[4]{", "speed_rows[9]{", "total: 72 clips", "seeded_starts: 54",
                 "starts_by_hand: 18", "export[2]{orientation,size,fps,format}:",
                 "  portrait,1080x1920,30,H.264 MP4",
                 "  landscape,1920x1080 (or the source's size if smaller),30,H.264 MP4",
                 "help[2]:"):
        assert text in out


def test_spans_writes_nothing(fake_films, tmp_path, capsys):
    path = tmp_path / "plan.csv"
    assert rp.main(["--spans", "--plan", str(path)]) == 0
    assert "free_spans[11]{film_id,from_s,to_s,length_s}:" in capsys.readouterr().out
    assert not path.exists()


def test_missing_film_is_an_error(fake_films, monkeypatch, tmp_path, capsys):
    def missing(film):
        raise FileNotFoundError(f"No raw film found for {film!r}")
    monkeypatch.setattr(rp, "raw_film_path", missing)
    assert rp.main(["--plan", str(tmp_path / "plan.csv")]) == 1
    assert "error: No raw film found" in capsys.readouterr().out


def test_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as exc:
        rp.main(["--nope"])
    assert exc.value.code == 2
