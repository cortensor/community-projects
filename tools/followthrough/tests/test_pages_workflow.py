"""The public Pages workflow publishes only the offline fixture digest, in both languages, with no secrets."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_uses_fixture_sweep_only() -> None:
    text = _text()
    assert "sweep --fixture" in text
    assert "--live" not in text


def test_no_secrets_or_keys() -> None:
    text = _text()
    for needle in ("secrets.", "ANTHROPIC_API_KEY", "GITHUB_TOKEN", "HF_TOKEN"):
        assert needle not in text


def test_both_languages_published() -> None:
    text = _text()
    assert 'for lang in en ms' in text
    assert "scripts/build_pages.py runs _site runs-latest" in text


def test_minimal_permissions() -> None:
    text = _text()
    assert "contents: read" in text and "pages: write" in text and "id-token: write" in text
    assert "contents: write" not in text


PAGE_COUNT = re.compile(r'test "\$\(find _site -name index\.html \| wc -l\)" = (\d+)')


def _expected_pages(workflow: Path) -> int:
    found = PAGE_COUNT.findall(workflow.read_text(encoding="utf-8"))
    assert len(found) == 1, f"{workflow.name} must check the page count exactly once"
    return int(found[0])


def _build_site(tmp_path: Path) -> Path:
    """The site-build step of pages.yml, run in-process: a fixture sweep per language, then build_pages.py."""
    from followthrough import cli
    for lang in ("en", "ms"):
        assert cli.main(["sweep", "--fixture", "--lang", lang, "--out", str(tmp_path / "runs" / lang)]) == 0
    spec = importlib.util.spec_from_file_location("build_pages", ROOT / "scripts" / "build_pages.py")
    assert spec and spec.loader
    build_pages = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_pages)
    site = tmp_path / "_site"
    build_pages.build(tmp_path / "runs", site, latest=tmp_path / "runs-latest")  # no cached daily sweep yet
    return site


@pytest.mark.parametrize("name", ["pages.yml", "sweep.yml"])
def test_page_count_check_matches_the_site_build(name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Both workflows fail the deploy when the count is wrong, so the number must be what build_pages.py really writes.
    site = _build_site(tmp_path)
    capsys.readouterr()
    assert len(list(site.rglob("index.html"))) == _expected_pages(WORKFLOW.parent / name)


def test_keeps_the_daily_sweep_page() -> None:
    # Pages replaces the whole site: the newest daily sweep comes back from the cache sweep.yml saves (ADR 0029).
    text = _text()
    assert "actions/cache/restore@v4" in text and "restore-keys: latest-run-" in text
    assert "actions/cache/save" not in text
