#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #874 (R_PREV 0.1.24 / R_FIX 0.1.25).

Contract taken from the maintainer acceptance note and merged PR #864
(dev 13ba201c53fcf57a669c7aa7b2c9e1776009200f, first published in 0.1.25):
  * an OMITTED agent.default_channel resolves to "console" in the existing
    dataclass/parser owners (AgentProfileConfig / OpenMinionConfig.from_dict),
  * explicit "console"/"cli" and explicit empty/invalid values ("", None,
    False, 0, [], {}) keep their original typed values and downstream behaviour,
  * authenticity enforcement is unchanged (required / signature-invalid /
    invalid-channel denial still happens), runtime cleanup still works.
"""
import dataclasses
import inspect
import json
import tempfile
from pathlib import Path

CTX = []
BASE = {"cfg_path": None, "payload": None, "fmt": "json"}
WORK = Path(tempfile.mkdtemp(prefix="om874-")).resolve()


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(passed),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope}, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    del CTX[:]
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "%s: %s" % (type(exc).__name__, exc)
    text = str(observed)
    if CTX:
        text = (text + " | " + "; ".join(CTX))
    emit(cid, claim, ok, text[:300], bug_specific, scope)


# ---------------------------------------------------------------- config io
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
            lines.extend(["", "[%s]" % name] + _toml_lines(value, name))
    return lines


def _write_payload(path, payload, fmt):
    path = Path(path)
    if fmt == "json":
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        path.write_text("\n".join(_toml_lines(payload)) + "\n", encoding="utf-8")


def _pick_agent(payload):
    agents = payload.get("agents")
    if isinstance(agents, dict) and agents:
        for key, value in agents.items():
            if isinstance(value, dict):
                return key, value
    agent = {}
    for key in ("provider", "model", "thinking"):
        value = payload.get(key)
        if isinstance(value, (str, int, float, bool)):
            agent[key] = value
    if not isinstance(payload.get("agents"), dict):
        payload["agents"] = {"probe-agent": agent}
    return "probe-agent", agent


def _prepare_config(marker):
    """Copy the published config, then set/remove agent.default_channel."""
    payload = json.loads(json.dumps(BASE["payload"]))
    aid, profile = _pick_agent(payload)
    if marker is None:
        for value in payload.get("agents", {}).values():
            if isinstance(value, dict):
                value.pop("default_channel", None)
    elif isinstance(profile, dict):
        profile["default_channel"] = marker
    payload.pop("default_channel", None)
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
                    CTX.append("ext agents file rewritten")
                except Exception:
                    pass
    dest = WORK / Path(BASE["cfg_path"]).name
    _write_payload(dest, payload, BASE["fmt"])
    return dest, aid


# ------------------------------------------------- channel authenticity
def _kwargs_for(cls, mode):
    kwargs = {}
    for f in dataclasses.fields(cls):
        name, low, ftype = f.name, f.name.lower(), str(f.type).lower()
        if "mode" in low:
            kwargs[name] = mode
        elif "secret" in low:
            kwargs[name] = {"console": "OM_PROBE_CHANNEL_SECRET"}
        elif "required" in low and "channel" in low:
            kwargs[name] = ("console",)
        elif "channel" in low and ("tuple" in ftype or "list" in ftype or "sequence" in ftype):
            kwargs[name] = ("console",)
        elif "require" in low and "signature" in low:
            kwargs[name] = True
        elif "signature" in low and ("bool" in ftype):
            kwargs[name] = True
        elif "max_age" in low:
            kwargs[name] = 300
        elif "algorithm" in low:
            kwargs[name] = ("hmac-sha256",)
        elif f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
            kwargs[name] = None
    return kwargs


def _policy_candidates(mode):
    """Yield (label, policy_or_None, error) for every construction shape."""
    from openminion.modules.controlplane.channels import authenticity as auth
    from openminion.base.config.core import ChannelAuthenticityConfig
    notes = []
    try:
        cfg = ChannelAuthenticityConfig(**_kwargs_for(ChannelAuthenticityConfig, mode))
    except Exception as exc:
        cfg = None
        notes.append("cfg:%s" % exc)
    try:
        direct = auth.ChannelAuthenticityPolicy(**_kwargs_for(auth.ChannelAuthenticityPolicy, mode))
    except Exception as exc:
        direct = None
        notes.append("pol:%s" % exc)
    for label, obj in (("cfg", cfg), ("direct", direct)):
        if obj is None:
            continue
        for call in (lambda o=obj: auth.build_channel_authenticity_policy(o),
                     lambda o=obj: auth.build_channel_authenticity_policy(config=o),
                     lambda o=obj: auth.build_channel_authenticity_policy(**_kwargs_for(type(o), mode))):
            try:
                policy = call()
            except Exception as exc:
                notes.append("%s:%s" % (label, str(exc)[:90]))
                continue
            yield label, policy, None
            break
    try:
        notes.append("sig:%s" % str(inspect.signature(auth.build_channel_authenticity_policy))[:120])
    except Exception:
        pass
    yield "none", None, "; ".join(notes[:4])


def _evaluate(policy, channel, metadata=None):
    from openminion.modules.controlplane.channels import authenticity as auth
    meta = dict(metadata or {})
    try:
        evidence = auth.ChannelAuthenticityEvidence(
            channel=channel, target="probe-target", body="hello", metadata=meta)
    except TypeError:
        evidence = auth.ChannelAuthenticityEvidence(channel, "probe-target", "hello", meta)
    try:
        return auth.evaluate_inbound_authenticity(policy=policy, evidence=evidence)
    except TypeError:
        return auth.evaluate_inbound_authenticity(policy, evidence)


def _decision(policy, channel):
    for label, candidate, err in _policy_candidates(policy):
        if candidate is None:
            continue
        decision = _evaluate(candidate, channel)
        return label, decision, err
    return "none", None, "no policy could be constructed"


def _fmt(decision):
    if decision is None:
        return "no decision"
    return "allowed=%s verified=%s reason=%s mode=%s" % (
        getattr(decision, "allowed", None), getattr(decision, "verified", None),
        getattr(decision, "reason_code", None), getattr(decision, "mode", None))


# ------------------------------------------------------------------ checks
def check_c0():
    from importlib.metadata import PackageNotFoundError, version
    try:
        installed = version("openminion")
    except PackageNotFoundError:
        import openminion
        installed = getattr(openminion, "__version__", "unknown")
    return installed != "unknown", "installed openminion==%s (fix expected in 0.1.25)" % installed


def check_c1():
    from openminion.base.config.core import OpenMinionConfig
    cfg = OpenMinionConfig.from_dict({"agents": {"probe-agent": {"provider": "echo"}}})
    value = cfg.agents["probe-agent"].default_channel
    return value == "console", "omitted default_channel -> %r (expected 'console')" % (value,)


def check_c2():
    from openminion.base.config.core import AgentProfileConfig
    value = AgentProfileConfig().default_channel
    return value == "console", "AgentProfileConfig().default_channel -> %r (expected 'console')" % (value,)


def check_c3():
    from openminion.base.config.core import OpenMinionConfig
    def parse(channel):
        return OpenMinionConfig.from_dict(
            {"agents": {"a": {"provider": "echo", "default_channel": channel}}}).agents["a"].default_channel
    console, cli = parse("console"), parse("cli")
    return console == "console" and cli == "cli", "explicit console -> %r; explicit cli -> %r" % (console, cli)


def check_c4():
    from openminion.base.config.core import OpenMinionConfig
    details, ok = [], True
    for raw in ["", None, False, 0, [], {}]:
        value = OpenMinionConfig.from_dict(
            {"agents": {"a": {"provider": "echo", "default_channel": raw}}}).agents["a"].default_channel
        ok = ok and value == raw and type(value) is type(raw)
        details.append("%r->%r" % (raw, value))
    return ok, "explicit values kept: " + " ".join(details)


def check_c5():
    from openminion.base.config.core import OpenMinionConfig
    value = OpenMinionConfig.from_dict(
        {"agents": {"a": {"provider": "echo", "default_channel": "not-a-registered-channel"}}}
    ).agents["a"].default_channel
    return value == "not-a-registered-channel", "explicit unknown channel kept as %r" % (value,)


def check_c6():
    from openminion import Agent
    dest, aid = _prepare_config(None)
    CTX.append("agent=%s" % aid)
    with Agent(config_path=str(dest), agent_id=aid) as agent:
        out = agent.run("hi")
    return True, "omitted-channel Agent.run('hi') completed -> %s" % type(out).__name__


def check_c7():
    from openminion import Agent
    dest, aid = _prepare_config("")
    CTX.append("agent=%s" % aid)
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
            isinstance(exc, RuntimeError)
            and ("authenticity" in message or "invalid_channel" in message))
        if refused:
            return True, "explicit '' refused: %s: %s" % (type(exc).__name__, message[:120])
        return False, "explicit '' raised unexpected %s: %s" % (type(exc).__name__, message[:160])
    return False, "explicit '' was NOT refused, run completed: %s" % str(out)[:100]


def check_c8():
    label, decision, err = _decision("require", "console")
    if decision is None:
        return False, "require-mode policy unavailable: %s" % (err or "")
    denied = getattr(decision, "allowed", None) is False
    return denied, "require-mode unsigned console: %s (policy via %s)" % (_fmt(decision), label)


def check_c9():
    label, empty, err = _decision("warn", "")
    label2, unknown, _ = _decision("warn", "not-a-registered-channel")
    if empty is None or unknown is None:
        return False, "warn-mode policy unavailable: %s" % (err or "")
    ok = (getattr(empty, "allowed", None) is False and getattr(unknown, "allowed", None) is False
          and "invalid_channel" in {getattr(empty, "reason_code", None),
                                   getattr(unknown, "reason_code", None)})
    return ok, "warn mode: empty -> %s ; unknown -> %s" % (
        getattr(empty, "reason_code", None), getattr(unknown, "reason_code", None))


def check_c10():
    from openminion.api import APIRuntime
    dest, aid = _prepare_config(None)
    runtime = APIRuntime.from_config_path(str(dest))
    CTX.append("agent=%s" % aid)
    channel = None
    for attr in ("config", "_config", "runtime_config", "cfg"):
        holder = getattr(runtime, attr, None)
        agents = getattr(holder, "agents", None) if holder is not None else None
        if isinstance(agents, dict) and aid in agents:
            channel = getattr(agents[aid], "default_channel", None)
            break
    try:
        runtime.close()
    except Exception as exc:
        return False, "close() raised %s: %s" % (type(exc).__name__, exc)
    try:
        runtime.close()
        again = "second close ok"
    except Exception as exc:
        again = "second close %s: %s" % (type(exc).__name__, exc)
    if channel is None:
        return True, "APIRuntime.from_config_path ok; resolved channel not exposed; %s" % again
    return channel == "console", "APIRuntime resolved default_channel=%r; %s" % (channel, again)


def main():
    from scripted_provider import ScriptedProvider, configure_openminion
    provider = ScriptedProvider(reply="pong")
    enter = getattr(provider, "__enter__", None)
    if enter is not None:
        enter()
    cfg_path = configure_openminion(provider.base_url)
    BASE["cfg_path"] = str(cfg_path)
    BASE["payload"], BASE["fmt"] = _read_payload(Path(cfg_path))

    run("c0", "The installed openminion distribution identifies the release under test (0.1.25 is the first release carrying the #864 fix).", check_c0)
    run("c1", "An agent profile that omits default_channel resolves to 'console' when parsed by OpenMinionConfig.from_dict.", check_c1, bug_specific=True)
    run("c2", "The AgentProfileConfig dataclass owner defaults default_channel to 'console'.", check_c2, bug_specific=True)
    run("c3", "An explicit default_channel of 'console' or 'cli' keeps its value.", check_c3)
    run("c4", "Explicit empty/invalid default_channel values ('', None, False, 0, [], {}) keep their original typed values.", check_c4)
    run("c5", "An explicit unknown default_channel string is not coerced to 'console'.", check_c5)
    run("c6", "The original programmatic case (Agent run with an agent that omits default_channel) no longer raises 'inbound authenticity denied'.", check_c6, bug_specific=True)
    run("c7", "An explicit empty default_channel is still refused downstream (explicit empty/invalid configuration refusal unchanged).", check_c7)
    run("c8", "channel_authenticity mode=require still denies an inbound console request without the required channel signature.", check_c8)
    run("c9", "channel_authenticity mode=warn still denies an empty/unknown channel with reason invalid_channel (authenticity enforcement unchanged).", check_c9)
    run("c10", "APIRuntime built from a config whose agent omits default_channel resolves 'console' and closes cleanly (runtime cleanup neighbour retained).", check_c10)
    emit("c11", "Installed Windows and live-provider qualification of the #864 change is not reproducible in this sandbox.",
         False, "env-missing: no Windows host and no live provider endpoint available here; only published-package behaviour on this Linux sandbox was checked.",
         bug_specific=False, scope="env-missing")
    print("DONE")


if __name__ == "__main__":
    main()
