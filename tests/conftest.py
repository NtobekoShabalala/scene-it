"""Shared pytest fixtures."""

import numpy as np
import pytest

# Why 1234: AGENTS.md requires one fixed seed everywhere, so that any run can be
# reproduced exactly. Every generator, split and shuffle draws from this fixture
# rather than calling numpy's global random state.
DEFAULT_SEED = 1234


@pytest.fixture
def rng() -> np.random.Generator:
    """A seeded numpy generator, identical on every run."""
    return np.random.default_rng(DEFAULT_SEED)
