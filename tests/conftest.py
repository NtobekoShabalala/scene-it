"""Shared pytest fixtures."""

import numpy as np
import pytest

from sceneit.config import DEFAULT_SEED


@pytest.fixture
def rng() -> np.random.Generator:
    """A seeded numpy generator, identical on every run."""
    return np.random.default_rng(DEFAULT_SEED)
