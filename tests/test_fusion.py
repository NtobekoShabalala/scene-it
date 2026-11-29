"""sceneit.fusion: when a path clears, and every branch of the fused decision."""

import pytest

from sceneit import fusion

T = fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2)


def _audio(film="a", start=10.0, score=0.5, valid=True):
    return fusion.audio_answer(film, start, score, valid, T)


def _video(film="a", start=10.1, confidence=0.5, other=0.3, valid=True, portrait=False):
    return fusion.video_answer(film, start, confidence, other, valid, portrait, T)


def test_clears_needs_a_film_a_valid_line_and_the_threshold():
    assert _audio().clears()
    assert _audio(score=0.01).clears()                  # at the threshold
    assert not _audio(score=0.009).clears()
    assert not _audio(valid=False).clears()
    assert not _audio(valid=None).clears()               # unknown validity never clears
    assert not _audio(film=None).clears()
    assert not fusion.NO_ANSWER.clears()


def test_video_score_depends_on_orientation():
    portrait = _video(confidence=0.9, other=0.15, portrait=True)
    assert (portrait.score, portrait.threshold) == (0.15, 0.2) and not portrait.clears()
    landscape = _video(confidence=0.15, other=0.0, portrait=False)
    assert (landscape.score, landscape.threshold) == (0.15, 0.1) and landscape.clears()


def test_one_path_clears():
    fused = fusion.fuse(_audio(), _video(confidence=0.01))
    assert (fused.film, fused.start_s, fused.branch) == ("a", 10.0, fusion.AUDIO_ONLY)
    fused = fusion.fuse(_audio(score=0.0), _video(film="b", start=3.0))
    assert (fused.film, fused.start_s, fused.branch) == ("b", 3.0, fusion.VIDEO_ONLY)


def test_agreeing_paths_take_audios_start():
    fused = fusion.fuse(_audio(start=10.0), _video(start=12.0))   # exactly 2.0 s apart
    assert (fused.film, fused.start_s, fused.branch) == ("a", 10.0, fusion.AGREE)
    assert fused.accepted


def test_disagreeing_paths_take_the_larger_score_over_threshold():
    # audio 0.02/0.01 = 2; video 0.5/0.1 = 5
    fused = fusion.fuse(_audio(score=0.02), _video(film="b", start=40.0))
    assert (fused.film, fused.branch) == ("b", fusion.DISAGREE_VIDEO)
    # same film, starts 2.1 s apart: a disagreement; audio 0.5/0.01 = 50 wins
    fused = fusion.fuse(_audio(start=10.0), _video(start=12.1))
    assert (fused.start_s, fused.branch) == (10.0, fusion.DISAGREE_AUDIO)


def test_disagreement_tie_goes_to_audio():
    fused = fusion.fuse(_audio(score=0.05), _video(film="b", confidence=0.5))  # 5 vs 5
    assert fused.branch == fusion.DISAGREE_AUDIO


def test_neither_clears_is_no_match():
    fused = fusion.fuse(_audio(valid=False), fusion.NO_ANSWER)
    assert (fused.film, fused.start_s, fused.branch) == (None, None, fusion.NO_MATCH)
    assert not fused.accepted


def test_default_thresholds_come_from_the_generated_module():
    from sceneit import fusion_thresholds as ft
    assert fusion.DEFAULT_THRESHOLDS == fusion.Thresholds(
        ft.AUDIO_CONFIDENCE_THRESHOLD, ft.LANDSCAPE_CONFIDENCE_THRESHOLD,
        ft.PORTRAIT_OTHER_FILMS_THRESHOLD)
    assert ft.AUDIO_CONFIDENCE_THRESHOLD == pytest.approx(ft.THRESHOLD_MARGIN * ft.AUDIO_NOISE_MAX)
