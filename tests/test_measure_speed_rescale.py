"""scripts/measure_speed_rescale.py: rescale, survival, step rule, identity."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest

from sceneit import fingerprint, synthetic, voting
from sceneit.config import DEFAULT_SEED
from sceneit.ingest import cut_clip

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "measure_speed_rescale.py"
_spec = importlib.util.spec_from_file_location("measure_speed_rescale", SCRIPT)
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)

_SKIP_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)

PEAKS = np.array([[10, 100], [20, 200], [40, 255]], dtype=np.int32)


def test_stretch_rescales_frames_only():
    out = ms.rescale_peaks(PEAKS, 1.25, ms.STRETCH)
    assert out.tolist() == [[12, 100], [25, 200], [50, 255]]


def test_tape_also_divides_bins():
    out = ms.rescale_peaks(PEAKS, 1.25, ms.TAPE)
    assert out.tolist() == [[12, 80], [25, 160], [50, 204]]


def test_bins_leaving_the_range_are_dropped():
    out = ms.rescale_peaks(PEAKS, 0.8, ms.TAPE)   # bin 255 / 0.8 ≈ 319 ≥ MAX_FREQ_BIN
    assert out[:, 1].max() < fingerprint.MAX_FREQ_BIN
    assert len(out) == 2


@pytest.mark.parametrize("family", [ms.TAPE, ms.STRETCH])
def test_speed_one_is_identity(family):
    assert ms.rescale_peaks(PEAKS, 1.0, family).tolist() == PEAKS.tolist()


def test_survival_counts_distinct_voters_on_true_film_within_window():
    matches = voting.build_matches(
        ["a", "a", "a", "b", "a"],
        [0.0, 0.0, 1.0, 1.0, 2.0],        # clip times
        [10.0, 10.05, 11.25, 11.25, 13.0],  # film times; speed 1.25, start 10
        [0, 0, 1, 2, 3],
    )
    count = ms.survival_count(matches, matches.query_time_s, "a", 1.25, 10.0)
    # voter 0 twice (counted once), voter 1 on the line, voter 2 wrong film,
    # voter 3 at offset 13 − 2.5 = 10.5 (outside ±0.1 s)
    assert count == 2
    assert ms.survival_count(matches, matches.query_time_s, "zzz", 1.25, 10.0) == 0


def test_baseline_start_flips_near_the_film_end():
    assert ms.baseline_start(100.0, 1.25, 24.0, film_s=1000.0) == 160.0
    assert ms.baseline_start(920.0, 1.25, 24.0, film_s=1000.0) == 860.0   # 920 + 60 + 30 > 1000


def test_step_rule_interpolates_on_the_worse_side():
    mags = [0.0, 0.1, 0.25, 0.5, 1.0, 2.0]
    # The worse side crosses 0.8 halfway between 0.25 (0.9) and 0.5 (0.7).
    curve = {0.0: 1.0}
    for m, plus, minus in zip(mags[1:], [0.95, 0.9, 0.7, 0.5, 0.2], [0.99, 0.95, 0.9, 0.8, 0.7]):
        curve[m], curve[-m] = plus, minus
    m, worst = ms.worst_side_curve(curve)
    assert m == mags and worst[2] == 0.9
    result = ms.step_from_curve(m, worst)
    assert result.step_pct == pytest.approx(2 * 0.375)
    assert not result.capped and not result.recovers


def test_step_rule_caps_and_flags_recovery():
    mags = [0.0, 1.0, 2.0]
    capped = ms.step_from_curve(mags, [1.0, 0.9, 0.85])
    assert capped.capped and capped.step_pct == 4.0
    recovering = ms.step_from_curve(mags, [1.0, 0.6, 0.9])
    assert recovering.recovers and recovering.step_pct == pytest.approx(2 * 0.5)


def test_speed_grid_contains_one_and_stays_in_range():
    grid = ms.speed_grid(1.0)
    assert any(abs(g - 1.0) < 1e-12 for g in grid)
    assert voting.SPEED_MIN <= min(grid) and max(grid) <= voting.SPEED_MAX
    below, above = ms.around(grid, 1.25)
    assert below <= 1.25 < above and above / below == pytest.approx(1.01)


def test_resample_ratio():
    assert ms.resample_ratio(1.25) == (5, 4)


def test_anchor_subset_keeps_every_nth_original_frame():
    peaks = np.array([[0, 5], [0, 9], [3, 7], [6, 1], [9, 2]], dtype=np.int32)
    frames = ms.anchor_frames(peaks, 2)
    assert frames.tolist() == [0, 6]
    hashes = [(11, 0), (12, 0), (13, 4), (14, 8), (15, 12)]
    assert ms.subset_hashes(hashes, frames, 4 / 3).tolist() == [11, 12, 14]


@_SKIP_FFMPEG
def test_peak_method_at_speed_one_reproduces_hashes_for_audio(tmp_path):
    film = tmp_path / "film.mp4"
    synthetic.build_film(0, film, seconds=30.0, seed=DEFAULT_SEED)
    clip = tmp_path / "clip.mp4"
    cut_clip(film, clip, start_s=5.0, duration_s=10.0)
    peaks = ms.clip_peaks(ms.clip_samples(clip))
    ms.check_identity(clip, peaks)   # asserts both families
    assert ms.peak_hashes(peaks, 1.0, ms.TAPE) == fingerprint.hashes_for_audio(clip)


def _survival_row(path, delta, true_count, baseline_count=0):
    return ms.SurvivalRow(path, "speed125", ms.TAPE, ms.PEAK, delta, 1.25, 100,
                          true_count, baseline_count, 1.0)


def test_survival_csv_round_trip_gives_the_same_step(tmp_path):
    rows = [_survival_row(f"c{i}.mp4", d, int(50 * (1 - abs(d))) + i)
            for i in range(3) for d in ms.DELTAS_PCT]
    path = tmp_path / "s.csv"
    ms.write_csv(path, list(ms.SURVIVAL_CSV_COLUMNS), ms.survival_records(rows))
    back = ms.read_survival_csv(path)
    assert [(r.path, r.delta_pct, r.true_count) for r in back] == \
        [(r.path, r.delta_pct, r.true_count) for r in rows]
    assert ms.steps(back, 0.5) == ms.steps(rows, 0.5)


def test_subset_ratios_shrink_with_sparser_anchors():
    rng = np.random.default_rng(DEFAULT_SEED)
    peaks = np.column_stack([rng.integers(0, 2000, 400), rng.integers(0, 200, 400)]).astype(np.int32)
    peaks = peaks[np.lexsort((peaks[:, 1], peaks[:, 0]))]
    query_hashes, distinct = ms.subset_ratios(peaks, 2.0, (1, 4, 16))
    assert query_hashes == len(fingerprint.compute_hashes(peaks))
    assert distinct[1] > distinct[4] > distinct[16] > 0


def test_step_a_speed_errors_keep_film_correct_sped_clips(tmp_path):
    path = tmp_path / "q.csv"
    path.write_text(
        "path,film_id,distortion_type,in_catalogue,audio_film,audio_speed\n"
        "a,f,speed125,true,f,1.0\n"       # 20% error, kept
        "b,f,speed125,true,g,1.25\n"      # wrong film, dropped
        "c,f,clean,true,f,1.0\n"          # not sped up, dropped
        "d,f,speed125p,true,f,1.25\n"     # exact, kept
    )
    errors = ms.step_a_speed_errors(path)
    assert [(p, round(v, 6)) for p, _, v in errors] == [("a", 20.0), ("d", 0.0)]
