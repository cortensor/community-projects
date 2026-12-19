"""The READMEs open with the frozen result (ADR 0030): the sentence under the first link row and the first image both come
from the tracked result file, and the old sweep figures (347 requests, 34 of 403, 13 of 36) are gone from the READMEs
and the landing text. Every number is read from docs/results and config/pages.toml, not written into this test."""

from __future__ import annotations

import json
import re
import tomllib
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CFG = tomllib.loads((ROOT / "config" / "pages.toml").read_text(encoding="utf-8"))
DOC = json.loads((ROOT / CFG["results_file"]).read_text(encoding="utf-8"))
MONTHS = {"en": "December", "ms": "Disember"}
READMES = {"en": "README.md", "ms": "README.ms.md"}
STALE = re.compile(r"\b(347 (?:GitHub requests|permintaan GitHub)|34 (?:of|daripada) 403|13 (?:of|daripada) 36)\b")


def lead(text: str) -> str:
    """The first paragraph after the centred header block."""
    body = text.split("</p>\n\n", 3)[3]
    return body.split("\n\n", 1)[0]


def numbers(sentence: str) -> list[int]:
    return [int(n.replace(",", "")) for n in re.findall(r"(?<![\w/#.])\d[\d,]*(?![\w.])", sentence)]


@pytest.mark.parametrize("lang", READMES)
def test_readme_opens_with_the_frozen_result(lang: str) -> None:
    text = (ROOT / READMES[lang]).read_text(encoding="utf-8")
    first = lead(text)
    when = datetime.fromisoformat(DOC["as_of"].replace("Z", "+00:00"))
    assert first.startswith(f"**{when.day} {MONTHS[lang]} {when.year} (UTC): {DOC['threads']} "), first
    c, http = DOC["counts"], DOC["run"]["http"]
    expected = [when.day, when.year, DOC["threads"], c["FOLLOW_UP_DUE"], c["MAINTAINER_REPLY_PENDING"],
                c["READY_TO_VERIFY"], http["requests"], http["non_get"]]
    assert numbers(first) == expected, first
    assert http["by_method"] == {"GET": http["requests"]}
    url = CFG["site_url"] + CFG["results_paths"][lang]
    assert f"]({url})" in first, first


@pytest.mark.parametrize("lang", READMES)
def test_first_readme_image_is_the_results_page(lang: str) -> None:
    text = (ROOT / READMES[lang]).read_text(encoding="utf-8")
    first = re.search(r'<img src="(docs/images/[^"]+)"', text)
    assert first, READMES[lang]
    shot = next((s for s in CFG["shots"]["readme"] if s["file"] == first[1]), None)
    assert shot is not None, f"{first[1]} is not made by scripts/shots.py"
    assert shot.get("page") == "results" and shot["lang"] == lang


@pytest.mark.parametrize("name", [*READMES.values(), "locales/en.toml", "locales/ms.toml"])
def test_old_sweep_figures_are_gone(name: str) -> None:
    found = STALE.findall((ROOT / name).read_text(encoding="utf-8"))
    assert not found, f"{name}: {found}"
