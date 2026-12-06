"""Integration tests: the real OpenMinion runtime against the local fake provider.

Offline and credential-free. Each test builds an isolated OpenMinion home with
``openminion setup --provider custom-openai-compatible`` pointed at the fake
server. The tests assert on MinionProbe's harness behaviour; where a probe
documents an OpenMinion bug we assert the *current* 0.1.8 behaviour and mark
the expectation with the issue draft it belongs to, so a fix upstream shows up
as an xpass/failure here and the matrix can be updated.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from minionprobe.core import PASS, FAIL, REGISTRY, ProbeContext, execute
from minionprobe.env import PROVIDERS, isolation_env
from minionprobe.fakeprovider import FakeProvider, FakeScript
from minionprobe.recorder import RECORDER
from minionprobe.runner import _prepare_local_home, _runtime_factory

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def local_ctx(tmp_path_factory):
    RECORDER.install()
    fake = FakeProvider(FakeScript()).start()
    base = tmp_path_factory.mktemp("homes")
    home = _prepare_local_home(base, fake)
    saved = {k: os.environ.get(k) for k in ("OPENMINION_HOME", "OPENMINION_DATA_ROOT")}
    os.environ.update(isolation_env(home))
    ctx = ProbeContext(
        provider=PROVIDERS["local"], home=home, run_id="pytest", out_dir=Path(base),
        runtime_factory=_runtime_factory(home), log=lambda _msg: None, extras={"fake": fake},
    )
    yield ctx
    ctx.close()
    fake.stop()
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_basic_turn_through_runtime_records_http_evidence(local_ctx):
    from openminion import Agent

    agent = Agent(runtime=local_ctx.runtime, agent_id="local")
    result, record = local_ctx.turn(agent, "hello fake", label="t", session_id=local_ctx.session("t"))
    assert result is not None and result.run_state == "completed"
    assert "FAKE-ANSWER(fake-model)" in result.text
    assert record.http["requests"] >= 1
    assert record.http["hosts"] == ["127.0.0.1"]
    assert record.http["models"] == ["fake-model"]


def test_decorated_tool_probe_passes_on_fake_provider(local_ctx):
    """The fake calls the first offered tool and echoes its result, so every
    harness check in tools.decorated_tool must hold (proves #248/#249 fixed)."""
    result = execute(REGISTRY["tools.decorated_tool"], local_ctx)
    failed = [c for c in result.checks if not c.ok]
    assert result.status == PASS, failed


def test_followup_probe_passes_after_upstream_fix_324(local_ctx):
    """openminion #324 (fixed by #334, released in 0.1.10): a follow-up
    Agent.run on the same session used to replay the first reply."""
    result = execute(REGISTRY["sessions.followup_not_replayed"], local_ctx)
    failed = [c for c in result.checks if not c.ok]
    assert result.status == PASS, failed


def test_rate_limit_after_tool_raises_provider_error_after_fix_326(local_ctx):
    """openminion #326 (fixed by #338): a 429 after a tool call used to come
    back as reply text with run_state=completed."""
    result = execute(REGISTRY["diagnostics.rate_limit_after_tool"], local_ctx)
    failed = [c for c in result.checks if not c.ok]
    assert result.status == PASS, failed
    assert not any(o["kind"] == "provider_error_returned_as_text" for o in result.observations)


def test_session_agent_mismatch_rejected_after_fix_325(local_ctx):
    """openminion #325 (fixed by #336): an explicit agent_id on another
    agent's session used to run silently on the owner's model. Now the
    mismatch is rejected before any provider I/O."""
    result = execute(REGISTRY["models.session_agent_binding"], local_ctx)
    failed = [c for c in result.checks if not c.ok]
    assert result.status == PASS, failed
    assert any(o["kind"] == "owner_mismatch_rejected" for o in result.observations)


def test_unreachable_provider_raises_provider_error(local_ctx):
    result = execute(REGISTRY["diagnostics.provider_unreachable"], local_ctx)
    assert result.status == PASS, result.checks


def test_skill_ingest_keeps_declared_skill_id_after_fix_329(local_ctx):
    """openminion #329 (fixed by #339): `skill ingest` used to store the file
    under skill_id 'skill' instead of the skill_id declared in its Metadata."""
    from minionprobe.env import ingest_skill, json_tail
    from minionprobe.runner import SKILL_TEMPLATE

    skill_file = local_ctx.home.root / "skills" / "pytest-329" / "SKILL.md"
    skill_file.parent.mkdir(parents=True, exist_ok=True)
    skill_file.write_text(SKILL_TEMPLATE.format(codename="CODENAME-PYTEST"), encoding="utf-8")
    payload = json_tail(ingest_skill(local_ctx.home, skill_file).stdout)
    assert payload.get("ok"), payload
    assert payload.get("skill_id") == "minionprobe.release_codename", payload
