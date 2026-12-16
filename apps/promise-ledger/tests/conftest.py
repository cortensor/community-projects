"""Shared pytest fixtures: space-in-path temp dirs and clean SQLite/runtime teardown."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture
def spaced_tmp_dir() -> Iterator[Path]:
    """Create a temp directory whose path explicitly contains a space (Windows edge case E6)."""
    root = Path(tempfile.mkdtemp(prefix="pl test dir "))
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)
