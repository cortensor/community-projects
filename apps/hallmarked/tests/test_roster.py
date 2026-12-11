import pytest
from pydantic import ValidationError

from conftest import RUBRIC_DIR
from hallmarked.roster import Roster, WorkerSpec, check_roster, load_roster, normalise_model, preflight


def roster(*specs, **kw):
    return Roster(workers=[WorkerSpec(id=i, provider=p, model=m) for i, p, m in specs], **kw)


@pytest.mark.parametrize("raw,want", [
    ("GPT-4.1-Mini", "gpt-4.1-mini"),
    ("openai/gpt-4.1-mini", "gpt-4.1-mini"),
    (" OpenAI/GPT-4.1-mini ", "gpt-4.1-mini"),
    ("meta-llama/llama-3.1-8b", "llama-3.1-8b"),
    ("gpt-4.1-mini", "gpt-4.1-mini"),
])
def test_normalise_model(raw, want):
    assert normalise_model(raw) == want


def test_two_models_two_providers_ok():
    v = check_roster(roster(("a", "openai", "gpt-4.1-mini"), ("b", "anthropic", "claude-x")), allow_echo=False)
    assert v.ok and not v.reduced and not v.offline and v.reasons == []


def test_same_model_through_two_providers_counts_once():
    v = check_roster(roster(("a", "openai", "gpt-4.1-mini"), ("b", "openrouter", "openai/gpt-4.1-mini")),
                     allow_echo=False)
    assert not v.ok and v.reasons


def test_one_provider_not_ok():
    v = check_roster(roster(("a", "openai", "m1"), ("b", "openai", "m2")), allow_echo=False)
    assert not v.ok


def test_three_slots_two_models_reduced():
    v = check_roster(roster(("a", "openai", "m1"), ("b", "anthropic", "m2"), ("c", "anthropic", "m2")),
                     allow_echo=False)
    assert v.ok and v.reduced


def test_three_models_three_slots_not_reduced():
    v = check_roster(roster(("a", "openai", "m1"), ("b", "anthropic", "m2"), ("c", "gemini", "m3")),
                     allow_echo=False)
    assert v.ok and not v.reduced


def test_empty_and_single_worker_not_ok():
    assert not check_roster(roster(), allow_echo=False).ok
    assert not check_roster(roster(("a", "openai", "m1")), allow_echo=False).ok


def test_echo_needs_flag():
    r = roster(("a", "echo", "echo"), ("b", "echo", "echo2"))
    v = check_roster(r, allow_echo=False)
    assert not v.ok and not v.offline and v.reasons
    v = check_roster(r, allow_echo=True)
    assert v.ok and v.offline


def test_echo_waives_two_provider_rule_only_with_flag():
    r = roster(("a", "echo", "echo"), ("b", "echo", "echo"), ("c", "echo", "echo"))
    v = check_roster(r, allow_echo=True)
    assert v.ok and v.offline and v.reduced


def test_worker_ids_validated():
    with pytest.raises(ValidationError):
        WorkerSpec(id="bad id!", provider="openai", model="m")
    with pytest.raises(ValidationError):
        WorkerSpec(id="", provider="openai", model="m")
    with pytest.raises(ValidationError):
        roster(("a", "openai", "m1"), ("a", "anthropic", "m2"))


def test_concurrency_defaults_and_override():
    r = roster(("a", "openai", "m1"), ("b", "cortensor-portal", "m2"))
    assert r.concurrency_for("cortensor-portal") == 1
    assert r.concurrency_for("openai") == 2
    r2 = roster(("a", "openai", "m1"), ("b", "cortensor-portal", "m2"),
                concurrency={"cortensor-portal": 3, "openai": 1})
    assert r2.concurrency_for("cortensor-portal") == 3
    assert r2.concurrency_for("openai") == 1
    assert r.concurrency == {"cortensor-portal": 1}


def test_load_roster_yaml(tmp_path):
    p = tmp_path / "roster.yaml"
    p.write_text("workers:\n  - {id: w1, provider: openai, model: m1}\n"
                 "  - {id: w2, provider: anthropic, model: m2}\nconcurrency: {openai: 4}\n")
    r = load_roster(p)
    assert [w.id for w in r.workers] == ["w1", "w2"] and r.concurrency_for("openai") == 4


@pytest.mark.slow
def test_preflight_echo_home_ok(tmp_path):
    from hallmarked.worker import prepare_home
    prepare_home(tmp_path / "h", "echo", "echo", RUBRIC_DIR)
    out = preflight(tmp_path / "h")
    assert out["ok"] is True and out["failed_checks"] == []
    assert out["summary"]["ok"] is True


@pytest.mark.slow
def test_preflight_uninitialised_home_does_not_raise(tmp_path):
    out = preflight(tmp_path / "empty")
    assert out["ok"] is False and out["failed_checks"] is not None and out.get("reason")


def test_preflight_missing_cli_does_not_raise(tmp_path, monkeypatch):
    monkeypatch.setattr("hallmarked.roster.openminion_cli", lambda: str(tmp_path / "nope"))
    out = preflight(tmp_path)
    assert out["ok"] is False and out["reason"]


def test_preflight_non_utf8_output_does_not_raise(tmp_path, monkeypatch):
    fake = tmp_path / "fakecli"
    fake.write_bytes(b"#!/bin/sh\nprintf '\\377\\376 not json'\nexit 0\n")
    fake.chmod(0o755)
    monkeypatch.setattr("hallmarked.roster.openminion_cli", lambda: str(fake))
    out = preflight(tmp_path)
    assert out["ok"] is False and out["reason"]


def test_preflight_non_utf8_inside_valid_json_is_tolerated(tmp_path, monkeypatch):
    fake = tmp_path / "fakecli"
    fake.write_bytes(b"#!/bin/sh\nprintf '{\"summary\":{\"ok\":true},\"checks\":[{\"id\":\"x\",\"status\":\"fail\",\"message\":\"bad \\377\"}]}'\n")
    fake.chmod(0o755)
    monkeypatch.setattr("hallmarked.roster.openminion_cli", lambda: str(fake))
    out = preflight(tmp_path)
    assert out["ok"] is False and out["failed_checks"][0]["name"] == "x"


def test_preflight_unexpected_exception_returns_not_ok(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr("hallmarked.roster.subprocess.run", boom)
    out = preflight(tmp_path)
    assert out["ok"] is False and "boom" in out["reason"]


def test_preflight_timeout_parameter(tmp_path, monkeypatch):
    fake = tmp_path / "fakecli"
    fake.write_text("#!/bin/sh\nsleep 5\n")
    fake.chmod(0o755)
    monkeypatch.setattr("hallmarked.roster.openminion_cli", lambda: str(fake))
    out = preflight(tmp_path, timeout_s=0.5)
    assert out["ok"] is False and out["reason"]


def test_provider_normalised_case_and_whitespace():
    assert WorkerSpec(id="a", provider=" OpenAI ", model="m").provider == "openai"
    v = check_roster(roster(("a", "OpenAI", "m1"), ("b", "openai ", "m2")), allow_echo=False)
    assert not v.ok


def test_two_distinct_providers_still_ok_after_normalisation():
    assert check_roster(roster(("a", "OpenAI", "m1"), ("b", "Anthropic", "m2")), allow_echo=False).ok


def test_echo_gate_is_case_insensitive():
    r = roster(("a", "Echo", "e1"), ("b", " ECHO", "e2"))
    assert not check_roster(r, allow_echo=False).ok
    v = check_roster(r, allow_echo=True)
    assert v.ok and v.offline


def test_concurrency_lookup_normalised():
    r = roster(("a", "Cortensor-Portal", "m1"), ("b", "openai", "m2"))
    assert r.concurrency_for("Cortensor-Portal ") == 1
    r2 = roster(("a", "openai", "m1"), ("b", "anthropic", "m2"), concurrency={"OpenAI": 3})
    assert r2.concurrency_for("openai") == 3


def test_model_normalising_to_empty_rejected():
    for bad in ("openai/", "  ", "/"):
        with pytest.raises(ValidationError):
            WorkerSpec(id="a", provider="openai", model=bad)


def test_echo_mixed_with_live_rejected_even_with_flag():
    r = roster(("a", "echo", "e"), ("b", "openai", "m"))
    for allow in (False, True):
        v = check_roster(r, allow_echo=allow)
        assert not v.ok and any("mixed" in x for x in v.reasons)


def test_preflight_env_is_clean_and_default_timeout(tmp_path, monkeypatch):
    import inspect
    assert inspect.signature(preflight).parameters["timeout_s"].default == 600
    dump = tmp_path / "env.txt"
    fake = tmp_path / "fakecli"
    fake.write_text(f"#!/bin/sh\nenv > '{dump}'\nprintf '{{\"summary\":{{\"ok\":true}},\"checks\":[]}}'\n")
    fake.chmod(0o755)
    monkeypatch.setattr("hallmarked.roster.openminion_cli", lambda: str(fake))
    monkeypatch.setenv("OPENMINION_CONFIG_ROOT", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-x")
    monkeypatch.setenv("CORTENSOR_API_KEY", "c-x")
    out = preflight(tmp_path / "home", provider="cortensor-portal")
    assert out["ok"] is True
    env = dict(l.split("=", 1) for l in dump.read_text().splitlines() if "=" in l)
    assert env["OPENMINION_HOME"] == str(tmp_path / "home") and "OPENMINION_CONFIG_ROOT" not in env
    assert "OPENAI_API_KEY" not in env and env["CORTENSOR_API_KEY"] == "c-x"
