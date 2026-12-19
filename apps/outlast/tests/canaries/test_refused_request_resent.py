"""Upstream canary: OpenMinion 0.1.27 sends a request again that the provider has refused
as too large (HTTP 413), nine times in all, exactly as it does for a 500.

Every status but 401, 403, 408, 429 and 504 becomes the code PROVIDER_ERROR
(modules/llm/providers/transport/curl.py), and PROVIDER_ERROR is in RETRYABLE_CODES
(modules/llm/runtime/flow.py). The Portal's preset is the exception: it resends nothing.
When a release stops resending a refused request, this canary fails and
docs/results/live-groq.md can say so.
"""

from __future__ import annotations

import time

import pytest
from openminion import Agent, ProviderError

from outlast.testing.stub_model import StubReply

pytestmark = [pytest.mark.canary, pytest.mark.slow]


def test_a_request_refused_as_too_large_is_sent_nine_times(stub):
    stub.script = lambda body: StubReply(status=413, content="Request too large")
    began = time.monotonic()
    with pytest.raises(ProviderError), Agent(
        instructions="Be brief.", session_id=f"canary-413-{time.time_ns()}"
    ) as agent:
        agent.run("say hi", timeout_seconds=300)
    assert len(stub.requests) == 9, f"{len(stub.requests)} requests in {time.monotonic() - began:.0f} s"
