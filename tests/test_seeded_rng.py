"""The seeded generator fixture must give the same numbers on every run."""

import numpy as np

# 1234 must match DEFAULT_SEED in conftest.py: this test is what keeps the
# fixture honest about being fixed.
FIXTURE_SEED = 1234


def test_rng_fixture_matches_the_fixture_seed(rng):
    expected = np.random.default_rng(FIXTURE_SEED).random(5)

    np.testing.assert_array_equal(rng.random(5), expected)
