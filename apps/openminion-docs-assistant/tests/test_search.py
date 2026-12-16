"""Offline unit tests for the docs search module.

No model, no network, no OpenMinion import: `pytest tests/`.
"""

from pathlib import Path

import pytest

from docs_assistant import search as s

DOCS = Path(__file__).resolve().parent.parent / "docs"


def test_tokenize_drops_stopwords():
    tokens = s.tokenize("How do I install the OpenMinion SDK?")
    assert "how" not in tokens
    assert "install" in tokens
    assert "openminion" in tokens
    assert "sdk" in tokens


def test_load_docs_finds_corpus():
    docs = s.load_docs(DOCS)
    assert len(docs) == 6
    assert docs[0]["path"] == "00-overview.md"
    assert docs[0]["title"] == "OpenMinion overview"


def test_search_ranks_installation_first():
    docs = s.load_docs(DOCS)
    hits = s.search("How do I install the OpenMinion SDK?", docs)
    assert hits, "expected at least one hit"
    assert hits[0]["path"] == "01-installation.md"
    assert "install" in hits[0]["snippet"].lower()


def test_search_ranks_providers_first():
    docs = s.load_docs(DOCS)
    hits = s.search("Which providers can I use, free or local?", docs)
    assert hits[0]["path"] == "02-providers.md"


def test_search_ranks_approvals_first():
    docs = s.load_docs(DOCS)
    hits = s.search("How do I make a tool require operator approval?", docs)
    assert hits[0]["path"] == "04-sessions-approvals.md"


def test_search_returns_empty_for_unknown_terms():
    docs = s.load_docs(DOCS)
    assert s.search("quantum banana spaceship", docs) == []
    assert s.search("the and of", docs) == []


def test_read_doc_ok_and_traversal_rejected():
    text = s.read_doc(DOCS, "01-installation.md")
    assert "openminion==0.1.25" in text
    with pytest.raises(ValueError):
        s.read_doc(DOCS, "../README.md")
    with pytest.raises(ValueError):
        s.read_doc(DOCS, "notes.txt")
    with pytest.raises(FileNotFoundError):
        s.read_doc(DOCS, "99-missing.md")
