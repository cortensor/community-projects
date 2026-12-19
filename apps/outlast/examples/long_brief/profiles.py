"""Provider profiles: which model provider a run talks to, and the OpenMinion home it uses.

Each profile gets an OpenMinion home of its own, made with OpenMinion's own setup command
and preset, so a run never touches the user's `~/.openminion` (and never meets upstream
issue #1209, where setting up one provider overwrites another's settings). The home's base
URL is pointed at the counting relay, which passes requests on to the real provider.

A key is read from the environment and stays there. Nothing here writes it anywhere.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import httpx

from outlast.testing.om_home import _cli
from outlast.testing.quota import Quota


class MissingKey(Exception):
    """The profile needs a key and the environment does not hold one."""


@dataclass(frozen=True)
class Profile:
    name: str
    preset: str           # value for `openminion setup --provider`
    model: str
    upstream: str | None  # the provider's base URL; None for an offline profile (the stub's address is known at run time)
    key_env: str          # the environment variable the preset reads its key from
    turn_timeout: float   # seconds, for Agent.run(timeout_seconds=...): what ends a slow turn
    label: str            # how results from this profile are labelled
    allowance: tuple[tuple[int, float], ...] = ()  # (requests, seconds): what a run paces itself to

    @property
    def offline(self) -> bool:
        return self.upstream is None


# turn_timeout: a turn is one to four requests. Groq's preset waits 120 s for a request and
# the Portal's 480 s; a turn may outlast one slow request and still have room for another.
#
# Two offline profiles, because OpenMinion treats the Portal differently from every other
# OpenAI-compatible provider: a request that fails or times out is sent again (nine in all)
# under the generic preset, and never under the Portal's ("cortensor_portal_no_idempotency"
# in its source). "stub-portal" is the stub behind the Portal's own preset, so an offline
# run goes down the same path a Portal run does.
#
# The Portal's free plan allows 100 requests in any 2 hours and 1,000 in any 7 days, counts
# the requests that fail, and refuses the rest with 429 (its usage page, read 2026-12-19).
# A run stays a little under both. Groq's allowance depends on the plan, so none is set;
# on its free plan this measurement cannot run at all (docs/results/live-groq.md).
PORTAL_ALLOWANCE = ((95, 7200.0), (950, 604800.0))

PROFILES: dict[str, Profile] = {
    profile.name: profile
    for profile in (
        Profile("stub", "custom-openai-compatible", "stub-1", None, "OPENAI_COMPATIBLE_API_KEY",
                60.0, "offline, stub model, generic preset"),
        Profile("stub-portal", "cortensor-portal", "oss-20b", None, "CORTENSOR_API_KEY",
                60.0, "offline, stub model, Cortensor Portal preset"),
        Profile("groq", "groq", "openai/gpt-oss-20b", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                180.0, "live, Groq"),
        Profile("portal", "cortensor-portal", "oss-20b", "https://api.cortensor.app/v1", "CORTENSOR_API_KEY",
                900.0, "live, Cortensor Portal", PORTAL_ALLOWANCE),
        Profile("portal-gemma4", "cortensor-portal", "gemma4", "https://api.cortensor.app/v1",
                "CORTENSOR_API_KEY", 900.0, "live, Cortensor Portal", PORTAL_ALLOWANCE),
    )
}

# Settings merged into agents.json for the lean profile. Each one is here because a count
# at the stub showed it saves a model request (tests/examples/test_profiles.py).
LEAN: dict = {
    "brain": {"auto_fact_extraction": {"enabled": False}},
}

OFFLINE_KEY = "offline-stub-key"  # what an offline profile puts in its key variable


def _merge(into: dict, extra: dict) -> None:
    for name, value in extra.items():
        if isinstance(value, dict) and isinstance(into.get(name), dict):
            _merge(into[name], value)
        else:
            into[name] = json.loads(json.dumps(value))


def check_key(profile: Profile) -> None:
    """Raise MissingKey when a live profile's key is not in the environment."""
    if not profile.offline and not os.environ.get(profile.key_env, "").strip():
        raise MissingKey(
            f"{profile.key_env} is not set. Put it in .env (never committed) and load it, "
            f"for example: set -a; source .env; set +a"
        )


def allowance_for(profile: Profile, folder: Path) -> Quota | None:
    """The record of the profile's request allowance, kept in `folder` under the provider's
    host name, so that every profile of one account shares it. None when the profile has
    no allowance to keep to."""
    if profile.offline or not profile.allowance:
        return None
    return Quota(Path(folder) / f"{httpx.URL(profile.upstream).host}.log", profile.allowance)


def build_home(profile: Profile, root: Path, *, base_url: str, lean: bool = True) -> dict[str, str]:
    """Set up an OpenMinion home for `profile` under `root`, talking to `base_url`.

    Runs `openminion setup` with the profile's preset (it makes no provider request), then
    points the default connection at `base_url` and, when `lean`, merges LEAN in. Returns
    the environment variables a process must set to use the home. A real key is never
    among them: OpenMinion reads it from the caller's environment. For an offline profile
    the key variable is among them, set to a made-up value, so that a real key in the
    caller's environment is not used by the run.
    """
    check_key(profile)
    env = {"OPENMINION_HOME": str(root)}
    if profile.offline:
        env[profile.key_env] = OFFLINE_KEY
    root.mkdir(parents=True, exist_ok=True)
    command = [_cli(), "setup", "--provider", profile.preset, "--model", profile.model, "--no-chat"]
    if profile.preset.startswith("custom-"):
        command += ["--base-url", base_url]
    done = subprocess.run(command, env={**os.environ, **env}, capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise RuntimeError(f"openminion setup failed: {done.stdout[-500:]}{done.stderr[-500:]}")

    config = root / ".openminion" / "agents.json"
    data = json.loads(config.read_text())
    agent = data["agents"][data["default_agent"]]
    for connection in agent["model_connections"].values():
        if connection.get("default"):
            connection.setdefault("provider_config_overrides", {})["base_url"] = base_url
    data["providers"][agent["provider"]]["base_url"] = base_url
    if lean:
        _merge(data, LEAN)
    config.write_text(json.dumps(data, indent=2))
    return env
