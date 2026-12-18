"""Shared fixtures: a tiny runbook catalog, a document, and a temp ledger."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SAMPLE = """---
name: rb-test-webhook
description: Test runbook for the webhook.
status: verified
risk: low
tags: [payments, webhook]
keywords: [웹훅, webhook]
version: 1
verification:
  - the ratio is back to normal
---

<!--marker:RBTESTS-->

## Summary

A short runbook used by the tests.

## Triage (first 5 minutes)

Check `payments_webhook_http_5xx_ratio` first, then count failures with `grep -c "HTTP 500" /var/log/webhook.log`.

Read the dead-letter queue depth; above 100 means the consumer is stuck.

## Replay

Replay only after the ratio is below 0.5% for 15 minutes, then run `python -m payments.replay --batch 500`.

<!--marker:RBTESTE-->
"""


@pytest.fixture()
def runbook_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "runbooks"
    directory.mkdir()
    (directory / "rb-test-webhook.md").write_text(SAMPLE, encoding="utf-8")
    (directory / "rb-test-zz-other.md").write_text(
        SAMPLE.replace("name: rb-test-webhook", "name: rb-test-other")
        .replace("Test runbook for the webhook", "Test runbook for the CDN purge")
        .replace("RBTEST", "RBOTHER")
        .replace("payments_webhook_http_5xx_ratio", "cdn_purge_queue_depth")
        .replace("grep -c \"HTTP 500\" /var/log/webhook.log", "grep -c \"purge\" /var/log/cdn.log")
        .replace("Replay only after", "Purge only after"),
        encoding="utf-8",
    )
    return directory


@pytest.fixture()
def documents(runbook_dir: Path):
    from runbook_router.catalog import load_runbooks

    return load_runbooks(runbook_dir)


@pytest.fixture()
def document(documents):
    return documents[0]


@pytest.fixture()
def dataset():
    import json

    return json.loads((ROOT / "bench" / "eval_dataset.json").read_text(encoding="utf-8"))


@pytest.fixture()
def eval_dataset():
    from runbook_router.bench import EvalDataset

    return EvalDataset.load(ROOT / "bench" / "eval_dataset.json")


@pytest.fixture()
def all_documents():
    from runbook_router.catalog import load_runbooks

    return load_runbooks(ROOT / "runbooks")
