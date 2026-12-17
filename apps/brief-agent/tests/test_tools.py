"""Tests for BriefAgent tools.

Offline tests run by default. Live tests (real network) run only with
BRIEF_AGENT_LIVE=1, e.g.:  BRIEF_AGENT_LIVE=1 pytest -q
"""

import os

import pytest

from brief_agent.tools import BRIEFS_DIR, html_to_text, slugify

LIVE = os.environ.get("BRIEF_AGENT_LIVE") == "1"


def test_slugify():
    assert slugify("Cortensor Hackathon #5!") == "cortensor-hackathon-5"
    assert slugify("  A  B  ") == "a-b"
    assert slugify("!!!") == "brief"


def test_html_to_text_skips_script_and_style():
    html = (
        "<html><head><style>.x{color:red}</style>"
        "<script>var a = 1;</script></head>"
        "<body><h1>Title</h1><p>Hello <b>world</b></p></body></html>"
    )
    text = html_to_text(html)
    assert "Title" in text and "Hello world" in text
    assert "var a" not in text and "color:red" not in text


@pytest.mark.skipif(not LIVE, reason="live network test; set BRIEF_AGENT_LIVE=1")
def test_search_web_live():
    from brief_agent.tools import search_web

    out = search_web("Cortensor Hackathon 5", 3)
    assert "ERROR" not in out, out
    assert "http" in out


@pytest.mark.skipif(not LIVE, reason="live network test; set BRIEF_AGENT_LIVE=1")
def test_fetch_url_live():
    from brief_agent.tools import fetch_url

    out = fetch_url(
        "https://docs-v2.cortensor.network/ecosystem/hackathon-5/", 4000
    )
    assert "ERROR" not in out, out
    assert "Hackathon" in out


@pytest.mark.skipif(not LIVE, reason="live network test; set BRIEF_AGENT_LIVE=1")
def test_save_and_list_briefs_live(tmp_path, monkeypatch):
    from brief_agent import tools
    from brief_agent.tools import list_briefs, save_brief

    monkeypatch.setattr(tools, "BRIEFS_DIR", tmp_path)
    result = save_brief("Test Brief", "# Test Brief\n\nBody text.")
    assert "Saved to" in result
    saved = tmp_path / "test-brief.md"
    assert saved.exists()
    assert "Body text." in saved.read_text()
    listing = list_briefs()
    assert "test-brief.md" in listing
