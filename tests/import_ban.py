"""Shared check: a script of the sealed real-world set never reaches the matcher."""

import ast
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

BANNED = {f"sceneit.{name}" for name in (
    "voting", "index", "video_index", "audio_query", "fusion", "evaluate", "cli", "query",
    "fingerprint", "video_fingerprint", "speed_search", "distort")}


def direct_imports(script: str) -> set[str]:
    """Every module named by an import statement, `from sceneit import x` included."""
    names = set()
    for node in ast.walk(ast.parse((SCRIPTS / script).read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
    return names


def loaded_modules(script: str) -> set[str]:
    """Everything in sys.modules after importing the script in a fresh Python."""
    code = (f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); "
            f"import {Path(script).stem}; print('\\n'.join(sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return set(out.stdout.split())


def assert_never_reaches_matcher(script: str) -> None:
    assert not direct_imports(script) & BANNED
    loaded = loaded_modules(script)
    assert "sceneit.ingest" in loaded  # the probe really imported the script
    assert not loaded & BANNED
