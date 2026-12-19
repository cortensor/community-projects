"""Outlast keeps secrets out of what it stores.

An error text can carry one: a provider may repeat the key it was sent in its error
message, and OpenMinion passes that text on in its ProviderError.
"""

from __future__ import annotations

import pytest

from outlast.redact import scrub
from outlast.workflow import step, workflow
from tests.unit.helpers import Bench

KEY = "gsk_FAKEKEY0123456789abcdefXYZ"


@pytest.mark.parametrize("name", ["GROQ_API_KEY", "CORTENSOR_API_KEY", "OUTLAST_A2A_TOKEN", "DB_PASSWORD", "client_secret"])
def test_the_value_of_a_variable_named_like_a_secret_is_replaced(monkeypatch, name):
    monkeypatch.setenv(name, KEY)
    assert scrub(f"401 Incorrect API key provided: {KEY}. Check it.") == "401 Incorrect API key provided: ***. Check it."


def test_other_text_comes_back_as_it_was(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    monkeypatch.setenv("EDITOR", "an-editor-with-a-long-name")
    text = "ProviderError: 502 from upstream, an-editor-with-a-long-name was not involved"
    assert scrub(text) == text


def test_a_value_too_short_to_be_a_secret_is_left_alone(monkeypatch):
    monkeypatch.setenv("API_KEY", "false")
    assert scrub("the flag was false") == "the flag was false"


def test_a_secret_that_contains_another_is_replaced_whole(monkeypatch):
    monkeypatch.setenv("SHORT_TOKEN", "abcdefgh")
    monkeypatch.setenv("LONG_TOKEN", "abcdefgh-and-more")
    assert scrub("sent abcdefgh-and-more") == "sent ***"


def test_a_key_in_a_steps_error_is_not_kept_in_the_job_store(tmp_path, monkeypatch):
    monkeypatch.setenv("CORTENSOR_API_KEY", KEY)
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step
            def ask(ctx):
                raise RuntimeError(f"401 Incorrect API key provided: {KEY}")

        bench.start()
        bench.submit()
        job = bench.wait("k1", "DEAD")
        assert job.error["message"] == "401 Incorrect API key provided: ***"
    finally:
        bench.close()
    holding = [p.name for p in tmp_path.rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()]
    assert holding == []


def test_a_key_in_an_internal_error_is_not_kept_either(tmp_path, monkeypatch):
    monkeypatch.setenv("CORTENSOR_API_KEY", KEY)
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step
            def ask(ctx):
                return 1

        def broken(job_key, seq):
            raise RuntimeError(f"connection refused for token {KEY}")

        monkeypatch.setattr(bench.store, "step", broken)
        bench.start()
        bench.submit()
        job = bench.wait("k1", "DEAD")
        assert KEY not in str(job.error) and "***" in job.error["message"]
    finally:
        bench.close()
    holding = [p.name for p in tmp_path.rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()]
    assert holding == []


def test_a_key_cut_by_the_length_limit_leaves_no_part_of_itself(tmp_path, monkeypatch):
    """The text is cleaned before it is cut to 500 characters, not after."""
    monkeypatch.setenv("CORTENSOR_API_KEY", KEY)
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step
            def ask(ctx):
                raise RuntimeError("x" * 490 + KEY)

        bench.start()
        bench.submit()
        job = bench.wait("k1", "DEAD")
        assert KEY[:8] not in job.error["message"] and job.error["message"].endswith("***")
    finally:
        bench.close()


def test_a_reason_for_rejecting_a_job_is_cleaned_too(tmp_path, monkeypatch):
    from outlast.errors import Reject

    monkeypatch.setenv("OUTLAST_A2A_TOKEN", KEY)
    bench = Bench(tmp_path)
    try:
        @workflow("wf", registry=bench.registry)
        class Flow:
            @step
            def ask(ctx):
                raise Reject(f"the sender's token {KEY} is not allowed")

        bench.start()
        bench.submit()
        job = bench.wait("k1", "REJECTED")
        assert job.error == {"type": "Reject", "reason": "the sender's token *** is not allowed"}
    finally:
        bench.close()
