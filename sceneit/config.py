"""Project-wide settings shared by the package and the tests."""

# Why 1234: AGENTS.md requires one fixed seed everywhere, so that any run can be
# reproduced exactly. It lives here so tests and code cannot drift apart.
DEFAULT_SEED = 1234

# How far a clip's probed duration may miss its nominal length: exports end on
# a whole frame and AAC pads the end, up to a few hundredths of a second.
# Shared by sceneit.query (clip limits) and scripts/check_realworld_set.py.
DURATION_TOLERANCE_S = 0.1
