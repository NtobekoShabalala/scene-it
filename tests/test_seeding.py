"""sceneit/seeding.py: one seeded stream per clip and purpose."""

from sceneit.seeding import clip_rng


def test_clip_rng_stable_for_same_string():
    """Same relative path string and seed → identical first draw."""
    r1 = clip_rng("data/distorted/foo_clean.mp4", 42)
    r2 = clip_rng("data/distorted/foo_clean.mp4", 42)
    assert r1.integers(10**9) == r2.integers(10**9)


def test_clip_rng_differs_for_absolute_vs_relative():
    """Absolute path → different hash than relative path; must not be confused."""
    r1 = clip_rng("data/distorted/foo_clean.mp4", 42)
    r2 = clip_rng("/abs/path/data/distorted/foo_clean.mp4", 42)
    assert r1.integers(10**9) != r2.integers(10**9)


def test_clip_rng_streams_differ_by_purpose():
    """Same clip, different purpose -> independent streams."""
    r1 = clip_rng("data/realworld/clips/x_R1.mp4", 1234, "music")
    r2 = clip_rng("data/realworld/clips/x_R1.mp4", 1234, "make_realworld_clips")
    assert r1.integers(10**9) != r2.integers(10**9)
