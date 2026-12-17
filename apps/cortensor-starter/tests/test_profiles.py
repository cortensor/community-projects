"""The generated OpenMinion config: four agents, in-process, a default that can always start."""

from __future__ import annotations

import json

from cortensor_starter.paths import StarterPaths
from cortensor_starter.profiles import (
    PORTAL_BASE_URL,
    agent_entries,
    configured_model,
    default_agent,
    describe_profiles,
    write_config,
)


def test_profiles_follow_the_environment():
    profiles = describe_profiles({}, local_model=None)
    assert profiles["offline"].ready
    assert not profiles["local"].ready
    assert not profiles["portal"].ready and "CORTENSOR_API_KEY" in profiles["portal"].needs
    assert not profiles["router"].ready

    env = {"CORTENSOR_API_KEY": "k", "CORTENSOR_ROUTER_URL": "http://127.0.0.1:5010", "CORTENSOR_SESSION_ID": "7"}
    profiles = describe_profiles(env, local_model="gemma4:e2b")
    assert all(profile.ready for profile in profiles.values())


def test_default_agent_is_never_a_profile_that_cannot_start():
    assert default_agent(describe_profiles({}, local_model=None)) == "offline"
    assert default_agent(describe_profiles({"CORTENSOR_API_KEY": "k"}, local_model=None)) == "offline"
    assert default_agent(describe_profiles({}, local_model="llama3.1:8b")) == "local"


def test_portal_agent_stores_only_the_key_name():
    agents = agent_entries(describe_profiles({"CORTENSOR_API_KEY": "secret"}, None), {"CORTENSOR_API_KEY": "secret"})
    overrides = agents["portal"]["model_connections"]["cortensor-portal"]["provider_config_overrides"]
    assert overrides["api_key"] == ""
    assert overrides["api_key_env"] == "CORTENSOR_API_KEY"
    assert overrides["base_url"] == PORTAL_BASE_URL
    assert "secret" not in json.dumps(agents)


def test_router_session_is_written_only_when_it_is_a_real_id():
    env = {"CORTENSOR_ROUTER_URL": "http://127.0.0.1:5010", "CORTENSOR_SESSION_ID": "42"}
    agents = agent_entries(describe_profiles(env, None), env)
    overrides = agents["router"]["model_connections"]["cortensor-router"]["provider_config_overrides"]
    assert overrides["session_id"] == 42
    assert overrides["base_url"] == "http://127.0.0.1:5010"

    env["CORTENSOR_SESSION_ID"] = "abc"
    agents = agent_entries(describe_profiles(env, None), env)
    assert "session_id" not in agents["router"]["model_connections"]["cortensor-router"]["provider_config_overrides"]


def test_openminion_resolves_each_profile_to_its_own_route(project: StarterPaths):
    # Resolved by OpenMinion's own code, so this checks what a run really uses. Before the
    # fix, a plain run ignored these settings: the router ran on session 1 (#1133) and the
    # local profile ignored OLLAMA_HOST.
    from openminion.base.config.io import load_config
    from openminion.base.config.runtime.profile import build_runtime_config

    env = {
        "CORTENSOR_API_KEY": "k",
        "CORTENSOR_ROUTER_URL": "http://127.0.0.1:5010",
        "CORTENSOR_SESSION_ID": "42",
        "OLLAMA_HOST": "127.0.0.1:11500",
    }
    path = write_config(project, describe_profiles(env, local_model="llama3.1:8b"), env, force=False)
    config = load_config(str(path))
    router = build_runtime_config(config, agent_id="router").providers.cortensor
    assert router.base_url == "http://127.0.0.1:5010" and router.session_id == 42
    local = build_runtime_config(config, agent_id="local").providers.ollama
    assert local.base_url == "http://127.0.0.1:11500" and local.model == "llama3.1:8b"
    portal = build_runtime_config(config, agent_id="portal").providers.openai
    assert portal.base_url == PORTAL_BASE_URL and portal.api_key_env == "CORTENSOR_API_KEY"


def test_write_config_uses_the_official_init_and_stays_in_process(project: StarterPaths):
    profiles = describe_profiles({}, local_model="llama3.1:8b")
    path = write_config(project, profiles, {}, force=False)
    config = json.loads(path.read_text(encoding="utf-8"))
    assert set(config["agents"]) == {"offline", "local", "portal", "router"}
    assert config["default_agent"] == "local"
    assert config["runtime"]["process_mode"] == "single-process"
    assert config["runtime"]["daemon_auto_start"] is False
    assert configured_model(project, "local") == "llama3.1:8b"
    assert configured_model(project, "offline") == "echo"
    # A second run keeps the file and refreshes the agents in place.
    write_config(project, describe_profiles({}, local_model=None), {}, force=False)
    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["default_agent"] == "offline"


def test_the_local_profile_prefers_the_tested_model_family():
    from cortensor_starter.ollama import pick_model

    # llama3.1 is the family this starter ran end to end; Gemma 4 comes next.
    assert pick_model(["gemma4:e2b", "llama3.1:8b", "qwen3:8b"]) == "llama3.1:8b"
    assert pick_model(["qwen3:8b", "gemma4:e2b"]) == "gemma4:e2b"
    assert pick_model(["llama3.1:8b-ctx8k", "llama3.1:8b"]) == "llama3.1:8b"
    assert pick_model(["nomic-embed-text"]) is None
