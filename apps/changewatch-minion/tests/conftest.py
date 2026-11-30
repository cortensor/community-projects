"""Build a small, fully deterministic fixture repository for tests/demos."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "GIT_AUTHOR_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.com",
            "GIT_COMMITTER_NAME": "Fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.com",
            "HOME": str(repo.parent),
        },
    )


def _write(repo: Path, rel: str, text: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def build_fixture_repo(base: Path) -> Path:
    """Create a repo with two ranges:

    - ``v1..v2``: adds a pricing module change with no test change (risk),
      plus a docs tweak.
    - ``v2..v3``: fixes the pricing rounding and adds the missing test.
    """
    repo = base / "fixture-shop"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")

    _write(repo, "src/pricing.py", "def total(price, qty):\n    return price * qty\n")
    _write(repo, "src/cart.py", "from .pricing import total\n\n\ndef checkout(items):\n    return sum(total(p, q) for p, q in items)\n")
    _write(repo, "tests/test_cart.py", "from src.cart import checkout\n\n\ndef test_checkout():\n    assert checkout([(2, 3)]) == 6\n")
    _write(repo, "README.md", "# fixture shop\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial shop")
    _git(repo, "tag", "v1")

    # v2: behaviour change in pricing (float rounding), no test change.
    _write(
        repo,
        "src/pricing.py",
        "def total(price, qty):\n    # rounds each line to whole units\n"
        "    return round(price * qty)\n",
    )
    _write(repo, "docs/notes.md", "Pricing now rounds per line.\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "round prices per line")
    _git(repo, "tag", "v2")

    # v3: keep cents instead, and add the missing pricing test.
    _write(
        repo,
        "src/pricing.py",
        "def total(price, qty):\n    # keep cents; round only the final sum\n"
        "    return round(price * qty, 2)\n",
    )
    _write(
        repo,
        "tests/test_pricing.py",
        "from src.pricing import total\n\n\ndef test_total_keeps_cents():\n"
        "    assert total(1.005, 2) == 2.01\n",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "keep cents in pricing; add pricing test")
    _git(repo, "tag", "v3")
    return repo


@pytest.fixture(scope="session")
def fixture_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture_repo(tmp_path_factory.mktemp("fixture"))
