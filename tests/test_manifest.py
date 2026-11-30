"""sceneit/manifest.py: the one manifest reader, shared with evaluate."""

import ast
from pathlib import Path

from sceneit import evaluate, manifest


def test_evaluate_uses_the_same_reader():
    for name in ("MANIFEST_PATH", "MANIFEST_COLUMNS", "ManifestRow", "load_manifest"):
        assert getattr(evaluate, name) is getattr(manifest, name)


def test_manifest_imports_nothing_from_the_package():
    tree = ast.parse(Path(manifest.__file__).read_text())
    modules = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not any(m.startswith("sceneit") for m in modules)
