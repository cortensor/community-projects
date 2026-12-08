"""SDK agent fixture shared by the offline boundary tests."""

import pytest

import claim_ledger.agent as agent_module
from tests.sdk_boundary_support import config, reset_session, session_agent


class SessionAgent:
    """Restore the prior fixture session when an attempt finishes."""

    def __init__(self, provider, **kwargs):
        self.provider = provider
        self.previous = provider.session_stack[-1] if provider.session_stack else None
        self.agent = session_agent(provider, **kwargs)

    def __enter__(self):
        self.agent.__enter__()
        return self

    def __exit__(self, *args):
        try:
            return self.agent.__exit__(*args)
        finally:
            reset_session(self.provider, self.previous)

    def run(self, *args, **kwargs):
        return self.agent.run(*args, **kwargs)


@pytest.fixture
def provider(tmp_path, monkeypatch):
    loopback = None

    def bind(instance):
        nonlocal loopback
        loopback = instance
        monkeypatch.setattr(
            agent_module, "Agent", lambda **kwargs: SessionAgent(instance, **kwargs)
        )
        loopback.config_path = config(tmp_path, monkeypatch, instance)
        return loopback

    yield bind
    if loopback is not None:
        loopback.close()
