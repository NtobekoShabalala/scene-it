"""sceneit.fusion: when a path clears, and every branch of the fused decision."""

import pytest

from sceneit import fusion

T = fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2)


def _audio(film="a", start=10.0, score=0.5, valid=True):
    return fusion.audio_answer(film, start, score, valid, T)


def _video(film="a", start=10.1, confidence=0.5, other=0.3, valid=True, portrait=False,
           images=5):
    return fusion.video_answer(film, start, confidence, other, images, valid, portrait, T)


def test_clears_needs_a_film_a_valid_line_and_the_threshold():
    assert _audio().clears()
    assert _audio(score=0.01).clears()                  # at the threshold
    assert not _audio(score=0.009).clears()
    assert not _audio(valid=False).clears()
    assert not _audio(valid=None).clears()               # unknown validity never clears
    assert not _audio(film=None).clears()
    assert not _audio(film=None, start=None, score=None, valid=None).clears()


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
    fused = fusion.fuse(_audio(valid=False), _video(film=None, start=None, confidence=None, valid=None))
    assert (fused.film, fused.start_s, fused.branch) == (None, None, fusion.NO_MATCH)
    assert not fused.accepted


# --- two film images (experiment 7) ---------------------------------------------


@pytest.mark.parametrize("images,clears", [(0, False), (1, False), (2, True), (3, True)])
def test_a_portrait_answer_needs_two_film_images(images, clears):
    assert _video(portrait=True, images=images).clears() is clears


@pytest.mark.parametrize("images", [0, 1, 2, None])
def test_landscape_answers_ignore_film_images(images):
    assert _video(portrait=False, images=images).clears()
    assert _video(portrait=False, images=images) == _video(portrait=False)


def test_an_unmeasured_count_is_judged_without_the_rule():
    assert _video(portrait=True, images=None).clears()   # a CSV from before experiment 7


def test_enough_images_do_not_rescue_a_weak_or_invalid_answer():
    assert not _video(portrait=True, images=9, other=0.19).clears()
    assert not _video(portrait=True, images=9, valid=False).clears()


def test_the_principle_fixes_the_minimum():
    assert fusion.MIN_FILM_IMAGES == 2


@pytest.mark.parametrize("images", [0, 1, 2])
@pytest.mark.parametrize("audio", [_audio(), _audio(film="b"), _audio(film="b", score=0.011),
                                   _audio(score=0.0)])
def test_the_rule_never_changes_the_films_named(audio, images):
    """Video names the same film at every count. Fused gives the answer it gave
    without the rule, audio's own cleared answer, or none; never a new film."""
    without, video = _video(portrait=True, images=None), _video(portrait=True, images=images)
    assert (video.film, video.start_s, video.score) == (
        without.film, without.start_s, without.score)
    allowed = {fusion.fuse(audio, without).film, audio.film if audio.clears() else None}
    assert fusion.fuse(audio, video).film in allowed


def test_a_rejected_video_that_won_a_disagreement_leaves_audios_answer():
    """The one case where the fused film changes: disagree_video -> audio_only."""
    audio = _audio(film="b", score=0.011)   # 1.1 x threshold; video is 1.5 x
    assert fusion.fuse(audio, _video(portrait=True, images=2)).branch == fusion.DISAGREE_VIDEO
    fused = fusion.fuse(audio, _video(portrait=True, images=1))
    assert (fused.film, fused.branch) == ("b", fusion.AUDIO_ONLY)


def test_default_thresholds_come_from_the_generated_module():
    from sceneit import fusion_thresholds as ft
    assert fusion.DEFAULT_THRESHOLDS == fusion.Thresholds(
        ft.AUDIO_CONFIDENCE_THRESHOLD, ft.LANDSCAPE_CONFIDENCE_THRESHOLD,
        ft.PORTRAIT_OTHER_FILMS_THRESHOLD)
    assert fusion.ONE_LINE_THRESHOLDS == fusion.Thresholds(
        ft.AUDIO_CONFIDENCE_THRESHOLD, ft.LANDSCAPE_CONFIDENCE_THRESHOLD,
        ft.PORTRAIT_ONE_LINE_OTHER_FILMS_THRESHOLD)
    assert ft.AUDIO_CONFIDENCE_THRESHOLD == pytest.approx(ft.THRESHOLD_MARGIN * ft.AUDIO_NOISE_MAX)
