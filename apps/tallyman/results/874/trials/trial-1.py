#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #874.

Contract (from the maintainer acceptance note / merged PR #864, dev
13ba201c53fcf57a669c7aa7b2c9e1776009200f, first published in 0.1.25):

  * an OMITTED agent.default_channel now resolves to "console" in the existing
    dataclass/parser owners (AgentProfileConfig / OpenMinionConfig.from_dict),
  * explicit "cli", explicit "console", and explicit empty/invalid values
    ("", None, False, 0, [], {}) keep their original typed values and
    downstream behaviour,
  * authenticity enforcement is unchanged (required / signature-invalid /
    invalid-channel denial still happens).
"""
import dataclasses
import json
import os
import sys
import tempfile
from pathlib import Path

CONTEXT = []
BASE = {"cfg_path": None, "payload": None, "fmt": "json"}
WORK = Path(tempfile.mkdtemp(prefix="om874-")).resolve()
SETUP_ERROR = None


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(passed),
                "observed": str(observed)[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


def run(cid, claim, fn, bug_specific=False, scope="here"):
    del CONTEXT[:]
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "%s: %s" % (type(exc).__name__, exc)
    if CONTEXT:
        observed = (str(observed) + " | " + "; ".join(CONTEXT))[:300]
    emit(cid, claim, ok, observed, bug_specific, scope)


# ---------------------------------------------------------------- payload io
def _read_payload(path):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    try:
        return json.loads(text), "json"
    except Exception:
        import tomllib

        return tomllib.loads(text), "toml"


def _toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    raise TypeError("unsupported toml value: %r" % (value,))


def _toml_lines(data, prefix=""):
    lines = []
    for key, value in data.items():
        if isinstance(value, dict) or value is None:
            continue
        lines.append("%s = %s" % (key, _toml_value(value)))
    for key, value in data.items():
        if isinstance(value, dict):
            name = "%s.%s" % (prefix, key) if prefix else key
            lines.append("")
            lines.append("[%s]" % name)
            lines.extend(_toml_lines(value, name))
    return lines


def _write_payload(path, payload, fmt):
    path = Path(path)
    if fmt == "json":
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        path.write_text("\n".join(_toml_lines(payload)) + "\n", encoding="utf-8")


def _deep_copy(payload):
    return json.loads(json.dumps(payload))


def _pick_agent(payload):
    agents = payload.get("agents")
    if isinstance(agents, dict) and agents:
        for key, value in agents.items():
            if isinstance(value, dict) and ("provider" in value or "model" in value):
                return key, value
        key = next(iter(agents))
        value = agents.get(key)
        return key, value if isinstance(value, dict) else {}
    agent = {}
    for key in ("provider", "model", "thinking"):
        value = payload.get(key)
        if isinstance(value, (str, int, float, bool)):
            agent[key] = value
    payload["agents"] = {"probe-agent": agent}
    return "probe-agent", agent


def _prepare_config(marker):
    """Write a config copy; marker=None removes default_channel everywhere."""
    payload = _deep_copy(BASE["payload"])
    aid, profile = _pick_agent(payload)
    if marker is None:
        for value in payload.get("agents", {}).values():
            if isinstance(value, dict):
                value.pop("default_channel", None)
    elif isinstance(profile, dict):
        profile["default_channel"] = marker
    payload.pop("default_channel", None)
    # external agents file, if the config points at one
    for key, value in list(payload.items()):
        if isinstance(value, str) and value.endswith(".json") and "agent" in value.lower():
            source = Path(BASE["cfg_path"]).parent / value
            if source.exists():
                try:
                    ext_payload, ext_fmt = _read_payload(source)
                    for ext_profile in (ext_payload.get("agents") or {}).values():
                        if isinstance(ext_profile, dict):
                            ext_profile.pop("default_channel", None)
                    ext_path = WORK / source.name
                    _write_payload(ext_path, ext_payload, ext_fmt)
                    payload[key] = str(ext_path)
                    CONTEXT.append("rewrote %s -> %s" % (key, ext_path.name))
                except Exception:
                    pass
    dest = WORK / Path(BASE["cfg_path"]).name
    _write_payload(dest, payload, BASE["fmt"])
    return dest, aid


# ------------------------------------------------------------- authenticity
def _kwargs_from_fields(cls, mode):
    kwargs = {}
    for field in dataclasses.fields(cls):
        name = field.name
        low = name.lower()
        ftype = str(field.type)
        if "mode" in low:
            kwargs[name] = mode
        elif "secret" in low:
            kwargs[name] = {}
        elif "channel" in low:
            kwargs[name] = ("console",) if "dict" not in ftype else {"console": {}}
        elif "require" in low or "signature" in low:
            kwargs[name] = True
        elif "max_age" in low:
            kwargs[name] = 300
        elif field.default is not dataclasses.MISSING:
            continue
        else:
            kwargs[name] = None
    return kwargs


def _make_policy(mode):
    from openminion.modules.controlplane.channels import authenticity as auth

    errors = []
    try:
        from openminion.base.config.core import ChannelAuthenticityConfig

        cfg = ChannelAuthenticityConfig(**_kwargs_from_fields(ChannelAuthenticityConfig, mode))
        for args in ((cfg,), ()):
            try:
                return auth.build_channel_authenticity_policy(*args), "builder(config)"
            except TypeError as exc:
                errors.append("builder(%r): %s" % (args, exc))
    except Exception as exc:
        errors.append("config: %s" % exc)
    try:
        return (
            auth.ChannelAuthenticityPolicy(**_kwargs_from_fields(auth.ChannelAuthenticityPolicy, mode)),
            "direct-dataclass",
        )
    except Exception as exc:
        errors.append("direct: %s" % exc)
    raise RuntimeError("cannot build authenticity policy (%s)" % "; ".join(errors[:3]))


def _evaluate(policy, channel, metadata=None):
    from openminion.modules.controlplane.channels import authenticity as auth

    meta = dict(metadata or {})
    try:
        evidence = auth.ChannelAuthenticityEvidence(
            channel=channel, target="probe-target", body="hello", metadata=meta
        )
    except TypeError:
        evidence = auth.ChannelAuthenticityEvidence(channel, "probe-target", "hello", meta)
    try:
        return auth.evaluate_inbound_authenticity(policy=policy, evidence=evidence)
    except TypeError:
        return auth.evaluate_inbound_authenticity(policy, evidence)


def _sanity():
    policy, how = _make_policy("warn")
    console = _evaluate(policy, "console")
    if getattr(console, "allowed", None) is not True:
        raise RuntimeError(
            "authenticity policy mis-built (warn-mode console allowed=%r reason=%r via %s)"
            % (getattr(console, "allowed", None), getattr(console, "reason_code", None), how)
        )
    return policy, how


# ------------------------------------------------------------------- checks
def check_c0():
    from importlib.metadata import PackageNotFoundError, version

    try:
        installed = version("openminion")
    except PackageNotFoundError:
        import openminion

        installed = getattr(openminion, "__version__", "unknown")
    ok = bool(installed) and installed != "unknown"
    return ok, "installed openminion==%s (fix expected first in 0.1.25)" % installed


def check_c1():
    from openminion.base.config.core import OpenMinionConfig

    cfg = OpenMinionConfig.from_dict({"agents": {"probe-agent": {"provider": "echo"}}})
    value = cfg.agents["probe-agent"].default_channel
    return value == "console", "omitted default_channel parsed as %r (expected 'console')" % (value,)


def check_c2():
    from openminion.base.config.core import AgentProfileConfig

    value = AgentProfileConfig().default_channel
    return value == "console", "AgentProfileConfig().default_channel == %r (expected 'console')" % (value,)


def check_c3():
    from openminion.base.config.core import OpenMinionConfig

    def parse(channel):
        payload = {"agents": {"a": {"provider": "echo", "default_channel": channel}}}
        return OpenMinionConfig.from_dict(payload).agents["a"].default_channel

    console, cli = parse("console"), parse("cli")
    ok = console == "console" and cli == "cli"
    return ok, "explicit console -> %r; explicit cli -> %r" % (console, cli)


def check_c4():
    from openminion.base.config.core import OpenMinionConfig

    details = []
    ok = True
    for raw in ["", None, False, 0, [], {}]:
        payload = {"agents": {"a": {"provider": "echo", "default_channel": raw}}}
        value = OpenMinionConfig.from_dict(payload).agents["a"].default_channel
        same = value == raw and type(value) is type(raw)
        ok = ok and same
        details.append("%r->%r" % (raw, value))
    return ok, "explicit values kept verbatim: " + "; ".join(details)


def check_c5():
    from openminion.base.config.core import OpenMinionConfig

    payload = {"agents": {"a": {"provider": "echo", "default_channel": "not-a-registered-channel"}}}
    value = OpenMinionConfig.from_dict(payload).agents["a"].default_channel
    return value == "not-a-registered-channel", "explicit unknown channel kept as %r" % (value,)


def check_c6():
    from openminion import Agent

    dest, aid = _prepare_config(None)
    CONTEXT.append("config=%s agent=%s" % (dest.name, aid))
    with Agent(config_path=str(dest), agent_id=aid) as agent:
        out = agent.run("hi")
    try:
        text = str(out)[:120]
    except Exception:
        text = "<unprintable>"
    return True, "agent %r run('hi') completed -> %s: %s" % (aid, type(out).__name__, text)


def check_c7():
    from openminion import Agent

    dest, aid = _prepare_config("")
    CONTEXT.append("config=%s agent=%s" % (dest.name, aid))
    try:
        with Agent(config_path=str(dest), agent_id=aid) as agent:
            out = agent.run("hi")
    except Exception as exc:
        message = str(exc)
        try:
            from openminion.base.config.base import ConfigError

            is_config_error = isinstance(exc, ConfigError)
        except Exception:
            is_config_error = False
        refused = is_config_error or (
            isinstance(exc, RuntimeError) and ("authenticity" in message or "invalid_channel" in message)
        )
        if refused:
            return True, "explicit empty default_channel refused: %s: %s" % (type(exc).__name__, message[:140])
        return False, "explicit empty default_channel raised unexpected %s: %s" % (type(exc).__name__, message[:180])
    return False, "explicit empty default_channel was NOT refused (run completed): %s" % str(out)[:120]


def check_c8():
    policy, how = _make_policy("require")
    console = _evaluate(policy, "console")
    allowed = getattr(console, "allowed", None)
    ok = allowed is False
    return ok, "require mode unsigned console -> allowed=%s verified=%s reason=%s mode=%s (policy via %s)" % (
        allowed,
        getattr(console, "verified", None),
        getattr(console, "reason_code", None),
        getattr(console, "mode", None),
        how,
    )


def check_c9():
    policy, how = _sanity()
    empty = _evaluate(policy, "")
    unknown = _evaluate(policy, "not-a-registered-channel")
    reasons = {getattr(empty, "reason_code", None), getattr(unknown, "reason_code", None)}
    ok = (
        getattr(empty, "allowed", None) is False
        and getattr(unknown, "allowed", None) is False
        and "invalid_channel" in reasons
    )
    return ok, "warn mode: empty channel allowed=%s reason=%s; unknown channel allowed=%s reason=%s (policy via %s)" % (
        getattr(empty, "allowed", None),
        getattr(empty, "reason_code", None),
        getattr(unknown, "allowed", None),
        getattr(unknown, "reason_code", None),
        how,
    )


def check_c10():
    from openminion.api import APIRuntime

    runtime = APIRuntime.from_config_path(str(BASE["cfg_path"]))
    runtime.close()
    second = "no error"
    try:
        runtime.close()
    except Exception as exc:
        second = "%s: %s" % (type(exc).__name__, exc)
    return True, "APIRuntime.from_config_path + close() ok; second close -> %s" % second


def main():
    global SETUP_ERROR
    try:
        from scripted_provider import ScriptedProvider, configure_openminion

        provider = ScriptedProvider(reply="pong")
        enter = getattr(provider, "__enter__", None)
        if enter is not None:
            enter()
        cfg_path = configure_openminion(provider.base_url)
        BASE["cfg_path"] = str(cfg_path)
        payload, fmt = _read_payload(Path(cfg_path))
        BASE["payload"] = payload
        BASE["fmt"] = fmt
    except Exception as exc:  # noqa: BLE001
        SETUP_ERROR = "%s: %s" % (type(exc).__name__, exc)

    run("c0", "The installed openminion distribution identifies the release under test (0.1.25 expected to carry the #864 fix).", check_c0)
    run("c1", "An agent profile that omits default_channel resolves to 'console' when parsed by OpenMinionConfig.from_dict.", check_c1, bug_specific=True)
    run("c2", "The AgentProfileConfig dataclass owner defaults default_channel to 'console'.", check_c2, bug_specific=True)
    run("c3", "An explicit default_channel of 'console' or 'cli' keeps its value.", check_c3)
    run("c4", "Explicit empty/invalid default_channel values ('', None, False, 0, [], {}) keep their original typed values.", check_c4)
    run("c5", "An explicit unknown default_channel string is not coerced to 'console'.", check_c5)
    run("c6", "The original programmatic case (Agent/APIRuntime run with an agent that omits default_channel) no longer raises 'inbound authenticity denied'.", check_c6, bug_specific=True)
    run("c7", "An explicit empty default_channel is still refused downstream (explicit empty/invalid configuration refusal unchanged).", check_c7)
    run("c8", "channel_authenticity mode=require still denies an unsigned inbound request (required/signature-invalid channel denial retained).", check_c8)
    run("c9", "channel_authenticity mode=warn still denies an invalid/empty channel (authenticity enforcement unchanged).", check_c9)
    run("c10", "APIRuntime created from the published config can be closed cleanly (runtime cleanup neighbour retained).", check_c10)

    emit(
        "c11",
        "Installed Windows and live-provider qualification of the #864 change is not reproducible in this sandbox.",
        False,
        "env-missing: no Windows host and no live provider endpoint; only the published-package behaviour on this Linux sandbox could be checked here.",
        bug_specific=False,
        scope="env-missing",
    )
    print("DONE")


if __name__ == "__main__":
    main()
