"""Project-wide settings shared by the package and the tests."""

# Why 1234: AGENTS.md requires one fixed seed everywhere, so that any run can be
# reproduced exactly. It lives here so tests and code cannot drift apart.
DEFAULT_SEED = 1234

# How far a clip's probed duration may miss its nominal length: exports end on
# a whole frame and AAC pads the end, up to a few hundredths of a second.
# Shared by sceneit.query (clip limits) and scripts/check_realworld_set.py.
DURATION_TOLERANCE_S = 0.1

# `sceneit serve` defaults. Here rather than in sceneit/serve.py so that the CLI
# parser can show them without loading FastAPI.
# 127.0.0.1: the service is for the GUI on this machine only (AGENTS.md safety);
# another host must be asked for explicitly with --host.
SERVE_HOST = "127.0.0.1"
# 8765: the port set by task S-1, clear of common dev servers (Vite 5173/4173,
# 3000, 8000).
SERVE_PORT = 8765
# The PWA's origins: Vite's dev server (5173) and `vite preview` (4173), which
# serves the built PWA with its service worker. More with --cors-origin.
SERVE_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)
