"""scripts/measure_multiscene.py: peeling lines, their spans and their images."""

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import measure_multiscene as ms  # noqa: E402

from sceneit import video_index, voting  # noqa: E402
from sceneit.video_index import BestWindow, VideoLookup  # noqa: E402

FPS = 5
FILM_S = {"film_a": 500.0, "film_b": 500.0}


def scene(film, film_start, first_frame, frames):
    """(film, clip time, film time, voter) per frame of a scene at speed 1."""
    return [(film, n / FPS, film_start + (n - first_frame) / FPS, n)
            for n in range(first_frame, first_frame + frames)]


def build(*scenes):
    rows = [r for s in scenes for r in s]
    return voting.build_matches(*zip(*rows))


def peel(matches, max_lines=12):
    return ms.peel(matches, np.arange(len(matches)), max_lines)


def rows_of(matches, clip_s=10.0, channel=ms.PICTURE, total=50, ratio=1.0, max_lines=12):
    p = ms.Pass("x.mp4", channel, ms.PRESENT, 0, ratio, total, clip_s)
    weights = ms.other_film_weights(matches, np.arange(len(matches)))
    return ms.line_rows(p, matches, peel(matches, max_lines), weights, FILM_S)


# --- peeling ---


def test_two_scenes_give_two_lines_best_first():
    found = peel(build(scene("film_a", 100.0, 0, 30), scene("film_a", 300.0, 30, 20)))
    assert [(x.line.film_id, round(x.line.start_s, 2), len(x.voters)) for x in found] == [
        ("film_a", 100.0, 30), ("film_a", 294.0, 20)]


def test_first_line_is_the_matchers_own():
    matches = build(scene("film_a", 100.0, 0, 30), scene("film_b", 300.0, 30, 20))
    assert peel(matches)[0].line == voting.best_line(matches)


def test_a_repeated_shot_is_counted_once():
    """Every frame also matches 200 s later: the first line uses the frames up."""
    found = peel(build(scene("film_a", 100.0, 0, 30), scene("film_a", 300.0, 0, 30)))
    assert len(found) == 1


def test_no_voter_is_used_twice():
    rng = np.random.default_rng(1234)
    n = 400
    matches = voting.build_matches(rng.choice(["film_a", "film_b"], n), rng.integers(0, 50, n) / 5,
                                   rng.integers(0, 200, n) / 5, rng.integers(0, 50, n))
    voters = np.concatenate([x.voters for x in peel(matches)])
    assert len(voters) == len(set(voters.tolist()))


def test_single_frames_are_not_lines():
    assert peel(build([("film_a", 0.0, 10.0, 0), ("film_a", 3.0, 200.0, 15)])) == []


def test_the_cap_stops_the_loop():
    scenes = [scene("film_a", 50.0 * i + 10, 5 * i, 5) for i in range(6)]
    assert len(peel(build(*scenes), 4)) == 4


def test_hidden_mode_drops_only_the_clips_own_films():
    matches = build(scene("film_a", 100.0, 0, 30), scene("film_b", 300.0, 0, 5))
    named = {mode: [x.line.film_id for x in ms.peel(matches, rows, 12)]
             for mode, rows in ms.modes(matches, frozenset({"film_a"}))}
    assert named == {ms.PRESENT: ["film_a"], ms.HIDDEN: ["film_b"]}
    assert [mode for mode, _ in ms.modes(matches, frozenset())] == [ms.PRESENT]


# --- evidence ---


def test_portrait_weight_equals_the_matchers():
    matches = build(scene("film_a", 100.0, 0, 30), scene("film_b", 400.0, 10, 5),
                    scene("film_b", 20.0, 10, 5))
    line = voting.best_line(matches)
    other = video_index.other_film_matches(matches, line)
    first = rows_of(matches)[0]
    assert first.evidence_other == pytest.approx(sum(1 / (1 + n) for n in other))
    assert first.support == len(other) == 30


def test_sound_evidence_is_the_tight_hashes():
    good = scene("film_a", 100.0, 0, 30)
    # Off by 0.1 s, evenly on both sides, so the fitted line stays where it is.
    loose = [(f, q, t + off, v + n) for off, n in ((0.1, 100), (-0.1, 200))
             for f, q, t, v in good[:4]]
    row = rows_of(build(good, loose), channel=ms.SOUND)[0]
    assert (row.support, row.tight) == (38, 30)


def test_resampled_times_are_given_in_clip_time():
    """A 1.25x tape clip, resampled 1.25x longer: overall speed 1.25."""
    row = rows_of(build(scene("film_a", 100.0, 0, 50)), clip_s=8.0, channel=ms.SOUND, ratio=1.25)[0]
    assert row.speed == pytest.approx(1.25)
    assert row.last_s == pytest.approx(9.8 / 1.25)
    assert row.start_s == pytest.approx(100.0)


def test_core_span_ignores_a_stray_voter():
    good = scene("film_a", 100.0, 0, 40)
    row = rows_of(build(good, [("film_a", 60.0, 160.0, 300)]), clip_s=70.0)[0]
    assert row.last_s == 60.0
    assert row.core_to_s < 8.0


# --- line validity ---


def test_own_span_can_never_reject():
    """Its votes lie on film frames, so the line is inside the film where it was voted."""
    rows = rows_of(build(scene("film_a", 0.0, 25, 20)))   # film second 0 at clip second 5
    assert (rows[0].valid_whole, rows[0].valid_own) == (False, True)


def test_stretched_span_is_the_whole_clip_for_one_line():
    assert ms.stretched_span(2.0, 4.0, [(2.0, 4.0)], 10.0) == (0.0, 10.0)
    assert not rows_of(build(scene("film_a", 0.0, 25, 20)))[0].valid_stretched


def test_stretched_span_stops_at_the_neighbours_votes():
    spans = [(0.0, 1.8), (2.0, 4.0), (6.0, 9.0)]
    assert ms.stretched_span(2.0, 4.0, spans, 10.0) == (1.8, 6.0)
    rows = rows_of(build(scene("film_b", 300.0, 0, 25), scene("film_a", 0.2, 25, 20)))
    assert [r.film for r in rows] == ["film_b", "film_a"]
    assert (rows[1].valid_whole, rows[1].valid_stretched) == (False, True)


# --- images ---


def lookup_of(matches, stored):
    """A VideoLookup whose match i landed on stored[i] through window 1."""
    best = tuple(BestWindow(0, 1, h) for h in stored)
    return VideoLookup(matches, tuple((1,) for _ in best), best, 50, 50)


FAR = [0x0, 0xFFFFFFFF, 0xFFFFFFFF00000000, 0xFFFF0000FFFF0000]


def test_one_line_counts_the_images_the_matcher_counts():
    matches = build(scene("film_a", 100.0, 0, 30))
    lookup = lookup_of(matches, [FAR[i // 8] for i in range(30)])
    peeled = peel(matches)
    landed = ms.landed_hashes(lookup, peeled[0].rows)
    assert video_index.cluster_count(list(landed.values())) == 4
    assert video_index.count_film_images(lookup, peeled[0].line) == 4


def test_one_still_picture_on_two_film_places_is_one_clip_image():
    """The case the clip side is for: two film images, one picture in the clip."""
    matches = build(scene("film_a", 100.0, 0, 20), scene("film_a", 300.0, 20, 20))
    lookup = lookup_of(matches, [FAR[0]] * 20 + [FAR[1]] * 20)
    row, = ms.film_rows("x.mp4", ms.PRESENT, lookup, peel(matches), dict.fromkeys(range(40), 7))
    assert (row.frames, row.film_images, row.clip_images) == (40, 2, 1)


# --- sound passes ---


class FakeSound:
    def __init__(self, ratios):
        self.ratios = ratios

    def matches(self, speed):
        return self.ratios[speed], 100, None


def sound_row(tight, speed, fit=voting.FIT_LINE):
    row = rows_of(build(scene("film_a", 100.0, 0, 30)), channel=ms.SOUND)[0]
    return replace(row, tight=tight, speed=speed, fit=fit, total=100)


def test_refine_follows_the_best_confirm_when_its_slope_is_off():
    clip = FakeSound({None: 1.0, 1.2: 1.2, 1.3: 1.3})
    passes = [[sound_row(90, 1.0)], [sound_row(5, 1.2)], [sound_row(20, 1.31)]]
    assert ms.refine_speed(clip, [None, 1.2, 1.3], passes) == 1.31
    passes[2] = [sound_row(20, 1.3)]
    assert ms.refine_speed(clip, [None, 1.2, 1.3], passes) is None
    passes[2] = [sound_row(20, 1.31, voting.FIT_REJECTED)]
    assert ms.refine_speed(clip, [None, 1.2, 1.3], passes) is None


def test_no_confirm_no_refine():
    assert ms.refine_speed(FakeSound({None: 1.0}), [None], [[sound_row(9, 1.0)]]) is None


def test_a_repeated_sound_is_measured_once_per_hidden_film(monkeypatch):
    class Audio:
        def __init__(self, value):
            self.samples = np.full(4, value)

    sounds = {"a.mp4": Audio(1.0), "b.mp4": Audio(1.0), "c.mp4": Audio(2.0)}
    asked = []

    def measured(conn, path, audio, own, film_seconds):
        asked.append((path, own))
        return [replace(sound_row(9, 1.0), path=path)], 100
    monkeypatch.setattr(ms, "decode_clip_audio", sounds.get)
    monkeypatch.setattr(ms, "clip_hashes", lambda audio: [1])
    monkeypatch.setattr(ms, "_measure_sound", measured)
    known, own = {}, frozenset({"film_a"})
    rows, total = zip(*(ms.measure_sound(None, p, own, FILM_S, known) for p in sounds))
    assert [p for p, _ in asked] == ["a.mp4", "c.mp4"]
    assert [r[0].path for r in rows] == list(sounds) and total == (100, 100, 100)
    ms.measure_sound(None, "a.mp4", frozenset(), FILM_S, known)
    assert asked[-1] == ("a.mp4", frozenset())


def test_groups_hold_the_clips_of_one_footage():
    def clip(name, start):
        row = ms.evaluate.ManifestRow(Path(name), "one_week", start, "clean", True, "dev")
        return ms.dev_clip(row)
    a, b, c = clip("a.mp4", 77.0), clip("b.mp4", 90.0), clip("c.mp4", 77.0)
    assert ms.groups_of([a, b, c]) == [[a, c], [b]]
    assert (ms.part_of([a, b, c], "1/2"), ms.part_of([a, b, c], "2/2")) == ([a, c], [b])
    assert ms.part_of([a, b, c], "1/1") == [a, c, b]
    with pytest.raises(AssertionError):
        ms.part_of([a, b, c], "3/2")


# --- clips and CSVs ---


@pytest.mark.parametrize("distortion,orientation,audio,clip_to", [
    ("clean", "landscape", "original", 10.0),
    ("crop916o+grade+resound", "portrait", "replaced", 10.0),
    ("crop916c+speed125p", "portrait", "original", 8.0),
])
def test_dev_clips_become_one_scene_clips(distortion, orientation, audio, clip_to):
    row = ms.evaluate.ManifestRow(Path("a.mp4"), "one_week", 77.0, distortion, True, "dev")
    clip = ms.dev_clip(row)
    assert (clip.orientation, clip.audio, len(clip.scenes)) == (orientation, audio, 1)
    assert clip.scenes[0].clip_to_s == clip_to
    assert clip.scenes[0].film_end_s == pytest.approx(87.0)


def test_only_dev_clips_can_be_loaded(monkeypatch):
    asked = []
    monkeypatch.setattr(ms, "load_manifest", lambda path, split: asked.append(split) or [])
    ms.load_clips(ms.DEV)
    assert asked == ["dev"]
    with pytest.raises(SystemExit):
        ms._parse_args(["--clips", "test"])


def test_rows_survive_the_csv(tmp_path):
    rows = rows_of(build(scene("film_a", 100.0, 0, 30), scene("film_a", 300.0, 30, 20)))
    ms.write_rows(tmp_path / "l.csv", ms.LineRow, rows)
    assert ms.read_rows(tmp_path / "l.csv", ms.LineRow) == rows
    clip = ms.ClipRow("x.mp4", 10.0, True, 50, 0, "", None, "", "", None, None, "", None, None,
                      None, 12.5)
    ms.write_rows(tmp_path / "c.csv", ms.ClipRow, [clip])
    assert ms.read_rows(tmp_path / "c.csv", ms.ClipRow) == [clip]
