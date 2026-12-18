"""Routing: lexical selection, Korean keywords, ordering."""

from __future__ import annotations

from runbook_router.catalog import load_runbooks
from runbook_router.router import Router, select_documents, tokenize


def test_english_question_routes_to_the_webhook_runbook(all_documents):
    hits = Router(all_documents).select("payment webhook returns 500s, what do I check first?", k=3)
    assert hits
    assert hits[0].skill_id.startswith("rb_01")


def test_korean_keywords_hit_english_runbooks(all_documents):
    hits = Router(all_documents).select("결제 웹훅이 500을 뱉어요", k=3)
    assert hits
    assert hits[0].skill_id.startswith("rb_01")


def test_tokenize_splits_identifiers_and_keeps_korean_bigrams():
    tokens = tokenize("payments_webhook_http_5xx_ratio 웹훅")
    assert "webhook" in tokens
    assert "payments" in tokens
    assert "웹훅" in tokens


def test_tokenize_handles_hyphenated_and_plural_forms():
    tokens = tokenize("re-run dead-letter clients 500s")
    assert "rerun" in tokens
    assert "letter" in tokens
    assert "client" in tokens
    assert "500" in tokens


def test_k_limits_and_orders_results(all_documents):
    hits = Router(all_documents).select("TLS certificate expires", k=2)
    assert len(hits) <= 2
    assert hits[0].score >= hits[-1].score


def test_select_documents_returns_documents(all_documents):
    picked = select_documents(all_documents, "TLS certificate expires", k=1)
    assert len(picked) == 1
    assert "tls" in picked[0].name


def test_no_match_returns_empty(all_documents):
    assert Router(all_documents).select("zzzz qqqq", k=3) == []


def test_small_catalog_reranks_a_question(runbook_dir):
    documents = load_runbooks(runbook_dir)
    hits = Router(documents).select("webhook 500s what do I check first", k=2)
    assert hits[0].skill_id == "rb_test_webhook"
    cdn = Router(documents).select("cdn purge queue depth", k=2)
    assert cdn[0].skill_id == "rb_test_other"
