"""Project-wide settings shared by the package and the tests."""

# Why 1234: AGENTS.md requires one fixed seed everywhere, so that any run can be
# reproduced exactly. It lives here so tests and code cannot drift apart.
DEFAULT_SEED = 1234
