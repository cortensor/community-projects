"""scripts/build_check.py (ADR 0034): the check page loads nothing from outside until pressed, and the files the
browser runs are the repository's own, byte for byte."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_check", ROOT / "scripts" / "build_check.py")
assert SPEC and SPEC.loader
build_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_check)
CFG = build_check.config.load("pages")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site")
    build_check.build(CFG, out, lambda lang, title: f"<!-- {lang} -->")
    return out


def test_copied_files_are_the_repository_files(site: Path) -> None:
    out = site / CFG["landing"]["assets_out"] / CFG["check"]["py_out"]
    assert CFG["check"]["files"]
    for rel in CFG["check"]["files"]:
        assert _sha(out / rel) == _sha(ROOT / rel), rel


def test_every_module_check_imports_is_copied() -> None:
    """A followthrough module imported by a copied file must be copied too, or Pyodide fails at import."""
    files = set(CFG["check"]["files"])
    for rel in (f for f in files if f.endswith(".py")):
        text = (ROOT / rel).read_text(encoding="utf-8").split("if TYPE_CHECKING:")[0]
        names = re.findall(r"^from followthrough(?:\.(\w+))? import ([\w, ]+)", text, re.MULTILINE)
        names += [(m, "") for m in re.findall(r"^from \.(\w+) import", text, re.MULTILINE)]
        for module, imported in names:
            wanted = [module] if module else [n.strip() for n in imported.split(",")]
            for name in wanted:
                if name and name != "__version__":
                    assert f"src/followthrough/{name}.py" in files, (rel, name)


@pytest.mark.parametrize("lang", list(CFG["check"]["paths"]))
def test_page_has_no_outside_request_before_the_button(site: Path, lang: str) -> None:
    html = (site / CFG["check"]["paths"][lang] / "index.html").read_text(encoding="utf-8")
    assert f'<html lang="{lang}">' in html
    srcs = re.findall(r'(?:src|href)="([^"]+)"', html)
    loaded = [u for u in re.findall(r'<(?:script|link|img|iframe)[^>]*(?:src|href)="([^"]+)"', html)]
    assert all(not u.startswith("http") or u.startswith(CFG["site_url"]) for u in loaded), loaded
    assert srcs
    data = json.loads(re.search(r'<script type="application/json" id="check-config">(.*?)</script>', html, re.DOTALL)[1])
    assert data["pyodide_url"] == CFG["check"]["pyodide_url"] and "/v" in data["pyodide_url"]
    assert set(data["strings"]) >= {"err_rate_limited", "err_not_found", "rate_left"}
    assert "{" not in html.split("<script")[0].split("</style>")[1]  # every text filled except the script's own


def test_pyodide_version_is_pinned() -> None:
    assert build_check.pyodide_version(CFG["check"]["pyodide_url"]).count(".") == 2
