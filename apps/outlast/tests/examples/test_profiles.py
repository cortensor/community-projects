"""Provider profiles: each lives in an OpenMinion home of its own and talks to its provider
through the counting relay. Here every profile is wired to the stub, with a made-up key, so
the Groq and Portal profiles are exercised without the network."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from openminion import Agent, ProviderError, TurnTimeoutError

from examples.long_brief.brief import agent_for, message_for, new_session
from examples.long_brief.competent import competent
from examples.long_brief.profiles import PROFILES, MissingKey, build_home
from outlast.testing.relay import Relay
from outlast.testing.stub_model import StubReply, request_kind

FAKE_KEY = "sk-test-SECRET123"


def wired(profile_name: str, root: Path, relay: Relay, monkeypatch, **options) -> Path:
    """Build the profile's home against the relay and make this process use it."""
    profile = PROFILES[profile_name]
    if profile.key_env:
        monkeypatch.setenv(profile.key_env, FAKE_KEY)
    for name, value in build_home(profile, root, base_url=relay.url, **options).items():
        monkeypatch.setenv(name, value)
    return root / ".openminion" / "agents.json"


def one_turn(message: str = "say hi", **options):
    with Agent(instructions="Be brief.", session_id=f"profile-{time.time_ns()}") as agent:
        return agent.run(message, **{"timeout_seconds": 60, **options})


def default_connection(config: Path) -> dict:
    data = json.loads(config.read_text())
    agent = data["agents"][data["default_agent"]]
    (connection,) = [c for c in agent["model_connections"].values() if c.get("default")]
    return connection


@pytest.mark.parametrize("name", ["stub", "stub-portal", "groq", "portal", "portal-gemma4"])
def test_each_profile_builds_an_isolated_home_that_talks_through_the_relay(stub, tmp_path, monkeypatch, name):
    stub.script = lambda body: StubReply(content="hi there")
    with Relay(stub.url) as relay:
        config = wired(name, tmp_path / "home", relay, monkeypatch)
        assert config.is_file()
        result = one_turn()
        assert "hi there" in result.text
        assert len(relay.seen) == len(stub.requests) >= 1
        assert all(seen.status == 200 for seen in relay.seen)
    assert {body["model"] for body in stub.requests} == {PROFILES[name].model}


def test_the_users_own_openminion_home_is_untouched(stub, tmp_path, monkeypatch):
    own = Path.home() / ".openminion"
    before = own.stat().st_mtime_ns if own.exists() else None
    stub.script = lambda body: StubReply(content="hi there")
    with Relay(stub.url) as relay:
        wired("portal", tmp_path / "home", relay, monkeypatch)
        one_turn()
    assert (own.stat().st_mtime_ns if own.exists() else None) == before


def test_a_missing_key_is_named_and_nothing_is_set_up(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    root = tmp_path / "home"
    with pytest.raises(MissingKey, match="GROQ_API_KEY"):
        build_home(PROFILES["groq"], root, base_url="http://127.0.0.1:9/openai/v1")
    assert not root.exists() or not any(root.iterdir())


def test_an_offline_profile_needs_no_key_and_keeps_a_real_one_out_of_the_run(tmp_path, monkeypatch):
    """The offline profiles use the presets' own key variables. A run with one of them sets
    the variable to a made-up value for its own process, so a real key that happens to be
    in the environment is not sent anywhere, not even to the stub."""
    monkeypatch.delenv("CORTENSOR_API_KEY", raising=False)
    profile = PROFILES["stub-portal"]
    assert profile.offline and PROFILES["stub"].offline and not PROFILES["portal"].offline
    env = build_home(profile, tmp_path / "a", base_url="http://127.0.0.1:9/v1")
    assert env["CORTENSOR_API_KEY"] == "offline-stub-key"
    monkeypatch.setenv("CORTENSOR_API_KEY", FAKE_KEY)
    assert build_home(profile, tmp_path / "b", base_url="http://127.0.0.1:9/v1")["CORTENSOR_API_KEY"] == "offline-stub-key"
    assert "offline" in profile.label and "Portal preset" in profile.label


def test_the_key_is_not_written_into_the_home(stub, tmp_path, monkeypatch):
    stub.script = lambda body: StubReply(content="hi there")
    with Relay(stub.url) as relay:
        wired("groq", tmp_path / "home", relay, monkeypatch)
        one_turn()
    holding = [str(path.relative_to(tmp_path)) for path in (tmp_path / "home").rglob("*")
               if path.is_file() and b"SECRET123" in path.read_bytes()]
    assert holding == []


@pytest.mark.canary
def test_each_preset_keeps_its_own_request_timeout(stub, tmp_path, monkeypatch):
    """OpenMinion's presets bring a request timeout each: 120 s for Groq, 480 s for the
    Portal. The profiles leave them alone, so the measurements are of the SDK as it ships.
    If this fails OpenMinion changed a preset: look at each profile's turn_timeout again."""
    with Relay(stub.url) as relay:
        groq = default_connection(wired("groq", tmp_path / "groq", relay, monkeypatch))
        portal = default_connection(wired("portal", tmp_path / "portal", relay, monkeypatch))
    groq_block = json.loads((tmp_path / "groq" / ".openminion" / "agents.json").read_text())["providers"]["groq"]
    assert groq_block["timeout_seconds"] == 120
    assert portal["provider_config_overrides"]["timeout_seconds"] == 480
    assert groq["provider_config_overrides"]["base_url"] == relay.url
    assert portal["provider_config_overrides"]["base_url"] == relay.url
    assert PROFILES["portal"].turn_timeout > 480 and PROFILES["groq"].turn_timeout > 120


@pytest.mark.canary
@pytest.mark.slow
def test_the_timeout_given_to_run_is_what_ends_a_slow_turn(stub, tmp_path, monkeypatch):
    """Finding: runtime.brain_turn_timeout_seconds does not end an Agent.run turn; the
    timeout_seconds passed to run() does. So a profile's patience is its turn_timeout.
    If this fails OpenMinion started applying the runtime setting to SDK turns."""
    stub.script = lambda body: StubReply(content="slow answer", delay=2.0)
    with Relay(stub.url) as relay:
        config = wired("stub", tmp_path / "home", relay, monkeypatch)
        data = json.loads(config.read_text())
        data["runtime"]["brain_turn_timeout_seconds"] = 1
        config.write_text(json.dumps(data))
        assert "slow answer" in one_turn("hi", timeout_seconds=30).text  # 2 s per request, limit "1"
        with pytest.raises(TurnTimeoutError):
            one_turn("hi", timeout_seconds=1)


# profile -> requests one turn puts on the wire when every request runs into the request
# timeout. Measured on openminion 0.1.27: the generic and Groq presets send it nine times,
# the Portal preset once (its setup text says so: "requests do not automatically retry").
RETRIED = {"stub": 9, "groq": 9, "portal": 1}


@pytest.mark.canary
@pytest.mark.slow
@pytest.mark.parametrize("name", list(RETRIED))
def test_requests_on_the_wire_when_every_request_times_out(stub, tmp_path, monkeypatch, name):
    """Finding: under the generic and Groq presets a request that reaches the provider's
    request timeout is sent again by OpenMinion, nine requests in all, before the turn
    fails; under the Portal preset it is sent once. So on the Portal every retry is the
    caller's to make, which is what Outlast's step budget is for. If a number here changes,
    OpenMinion changed its retries: update docs/results/long-brief-offline.md."""
    stub.script = lambda body: StubReply(content="too late", delay=2.0)
    with Relay(stub.url) as relay:
        config = wired(name, tmp_path / "home", relay, monkeypatch)
        data = json.loads(config.read_text())
        agent = data["agents"][data["default_agent"]]
        data["providers"][agent["provider"]]["timeout_seconds"] = 1
        for connection in agent["model_connections"].values():
            connection["provider_config_overrides"]["timeout_seconds"] = 1
        config.write_text(json.dumps(data))
        with pytest.raises(ProviderError):
            one_turn("hi", timeout_seconds=120)
        assert len(stub.requests) == RETRIED[name]


# profile -> answer requests one turn puts on the wire when the provider refuses every one
# with HTTP 502. The offline profile behind the Portal's preset behaves like the Portal's.
SENT_WHEN_REFUSED = {"stub": 9, "groq": 9, "portal": 1, "stub-portal": 1}


@pytest.mark.canary
@pytest.mark.slow
@pytest.mark.parametrize("name", list(SENT_WHEN_REFUSED))
def test_requests_on_the_wire_when_every_request_is_refused(stub, tmp_path, monkeypatch, name):
    """Finding: OpenMinion sends a request that came back with HTTP 502 again, nine in all,
    under the generic and Groq presets, and never under the Portal preset. Its source gives
    the reason for the Portal: retries are off because the Portal has no idempotency
    (reason code "cortensor_portal_no_idempotency"). So what a plain script survives on a
    failing provider depends on the preset, and the offline measurement is made behind the
    Portal's. If a number here changes, measure again and update the results page."""
    stub.script = lambda body: StubReply(status=502, content="bad gateway")
    with Relay(stub.url) as relay:
        wired(name, tmp_path / "home", relay, monkeypatch)
        with pytest.raises(ProviderError):
            one_turn("hi", timeout_seconds=120)
        assert len(stub.requests) == SENT_WHEN_REFUSED[name]
        assert [seen.status for seen in relay.seen] == [502] * SENT_WHEN_REFUSED[name]


# (profile, how the model replies, lean) -> the requests one turn puts on the wire, by kind.
# A typed turn ("plan") and a plain-text turn ("section") cost the same. Measured on
# openminion 0.1.27: three requests at most, one at least, and the same under both presets.
PER_TURN = {
    (name, reply, lean): [kind for kind, sent in (
        ("fact_extraction", not lean), ("entry", True), ("freshness_classify", reply == "plain")) if sent]
    for name in ("stub", "stub-portal") for reply in ("plain", "respond") for lean in (False, True)
}
assert PER_TURN[("stub-portal", "plain", False)] == ["fact_extraction", "entry", "freshness_classify"]
assert PER_TURN[("stub-portal", "plain", True)] == ["entry", "freshness_classify"]
assert PER_TURN[("stub-portal", "respond", False)] == ["fact_extraction", "entry"]
assert PER_TURN[("stub-portal", "respond", True)] == ["entry"]
DONE = {"plan": {"title": "Water", "sections": ["Why", "How", "Signs"]}}


@pytest.mark.canary
@pytest.mark.slow
@pytest.mark.parametrize(("name", "reply", "lean"), list(PER_TURN), ids=lambda value: str(value))
def test_requests_per_turn_default_against_lean(stub, tmp_path, monkeypatch, name, reply, lean):
    """What one turn of the brief costs in model requests, for each preset, each way the
    model can reply, and with and without the lean settings. Two things decide it:

      - the lean profile switches off the automatic fact-extraction request;
      - the freshness classifier request has no switch (it is skipped only for an empty
        request, an explicit tool request or a missing model); a model that answers
        through OpenMinion's respond(answer, freshness) call makes it unnecessary.

    If a number changes, OpenMinion changed what a turn costs: update the results page."""
    stub.script = competent(through_respond=reply == "respond")
    with Relay(stub.url) as relay:
        wired(name, tmp_path / "home", relay, monkeypatch, lean=lean)
        kinds = {}
        for step in ("plan", "section_1"):
            stub.requests.clear()
            with agent_for(step, session_id=new_session("count", step, 1))() as agent:
                agent.run(message_for(step, "Clean drinking water for five hundred birds", DONE), timeout_seconds=60)
            kinds[step] = [request_kind(body) for body in stub.requests]
    assert kinds == {"plan": PER_TURN[(name, reply, lean)], "section_1": PER_TURN[(name, reply, lean)]}


# profile -> requests on the wire for one plain-text turn whose classifier request is always
# refused: sent three times under the generic preset, once under the Portal's.
CLASSIFIER_REFUSED = {
    "stub": ["entry", "freshness_classify", "freshness_classify", "freshness_classify"],
    "stub-portal": ["entry", "freshness_classify"],
}


@pytest.mark.canary
@pytest.mark.slow
@pytest.mark.parametrize("name", list(CLASSIFIER_REFUSED))
def test_a_refused_classifier_request_does_not_fail_the_turn(stub, tmp_path, monkeypatch, name):
    """Finding: only the answer request decides whether a turn succeeds. When OpenMinion's
    own freshness classifier request is refused, the turn still returns the answer. So on
    a failing provider a plain-text turn is two requests, of which one must succeed.
    If this fails, a refused classifier request now fails the turn: the chance that a
    turn gets through drops, and the offline results must be measured again."""
    base = competent()

    def script(body: dict) -> StubReply:
        if request_kind(body) == "freshness_classify":
            return StubReply(status=502, content="bad gateway")
        return base(body)

    stub.script = script
    with Relay(stub.url) as relay:
        wired(name, tmp_path / "home", relay, monkeypatch)
        with agent_for("section_1", session_id=new_session("count", "section_1", 1))() as agent:
            result = agent.run(message_for("section_1", "Clean drinking water", DONE), timeout_seconds=60)
    assert "offline stub model" in result.text
    assert [request_kind(body) for body in stub.requests] == CLASSIFIER_REFUSED[name]
