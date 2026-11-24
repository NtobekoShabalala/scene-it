"""The seeded generator fixture must give the same numbers on every run."""

import numpy as np

from sceneit.config import DEFAULT_SEED


def test_rng_fixture_matches_the_default_seed(rng):
    expected = np.random.default_rng(DEFAULT_SEED).random(5)

    np.testing.assert_array_equal(rng.random(5), expected)
