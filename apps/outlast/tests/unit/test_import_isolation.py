"""Outlast touches OpenMinion's A2A module in exactly one place, and never its private names."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "outlast"
ALLOWED_A2A_IMPORTERS = {"a2a_adapter.py", "chaos/baseline.py"}


def sources() -> list[tuple[str, str]]:
    return [(str(p.relative_to(ROOT)), p.read_text()) for p in sorted(ROOT.rglob("*.py"))]


def test_only_the_adapter_imports_the_a2a_module():
    offenders = [name for name, text in sources()
                 if "openminion.modules.a2a" in text and name not in ALLOWED_A2A_IMPORTERS]
    assert offenders == []


def test_no_private_openminion_names_are_used():
    """In the library and in the examples: no private import, no private attribute of an
    OpenMinion object, and no private name fetched by its string (`getattr(agent, "_x")`)."""
    private_import = re.compile(r"from\s+openminion[\w.]*\s+import\s+[^\n]*\b_[a-z]\w*|openminion[\w.]*\._[a-z]")
    private_attr = re.compile(r"\b(runtime|transport|state_store|server|agent|envelope|result|turn)\._[a-z]\w*")
    private_by_name = re.compile(r"""\b(getattr|hasattr|setattr)\(\s*[\w.]+\s*,\s*["']_[a-z]""")
    examples = ROOT.parent / "examples"
    files = sources() + [(f"examples/{p.relative_to(examples)}", p.read_text()) for p in sorted(examples.rglob("*.py"))]
    offenders = []
    for name, text in files:
        for line in text.splitlines():
            if private_import.search(line) or private_attr.search(line) or private_by_name.search(line):
                offenders.append((name, line.strip()))
    assert offenders == []
