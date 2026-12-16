#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #874 (R_PREV 0.1.24 / R_FIX 0.1.25).

Contract (maintainer acceptance note; PR #864 by LHorTL, dev 13ba201c5, first
published in 0.1.25) and the merged tests in tests/base/test_config_shape_resolution.py:
  * an OMITTED agent.default_channel resolves to "console" in the existing
    dataclass/parser owners (AgentProfileConfig / OpenMinionConfig.from_dict),
  * explicit "console"/"cli" and explicit empty/invalid values ("", None, False,
    0, [], {}) keep their original typed values and downstream behaviour,
  * authenticity enforcement is unchanged (invalid-channel denial, required-mode
    denial) and runtime cleanup still works,
  * the original programmatic Agent / APIRuntime omitted-channel case must not
    raise RuntimeError any more.
"""
import importlib
import json
import re
import tempfile
import time
from pathlib import Path

WORK = Path(tempfile.mkdtemp(prefix="om874-")).resolve()
NOTES = []
BASE = {}
T0 = time.time()


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    text = str(observed)
    if NOTES:
        text = (text + " | " + "; ".join(NOTES))
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(passed),
        "observed": text[:300], "bug_specific": bool(bug_specific),
        "scope": scope}, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    del NOTES[:]
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


# ------------------------------------------------------------------ imports
def _import_first(names, modules):
    for mod in modules:
        try:
            m = importlib.import_module(mod)
        except Exception:
            continue
        for name in names:
            if hasattr(m, name):
                return getattr(m, name)
    raise ImportError("none of %s in %s" % (names, modules))


CONFIG_MODULES = ("openminion.base.config.core", "openminion.base.config",
                  "openminion.config", "openminion")
OpenMinionConfig = _import_first(["OpenMinionConfig"], CONFIG_MODULES)
AgentProfileConfig = _import_first(["AgentProfileConfig"], CONFIG_MODULES)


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
        return "[" + ", ".join(_toml_value(i) for i in value) + "]"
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


def _profiles(payload):
    agents = payload.get("agents")
    out = []
    if isinstance(agents, dict):
        for key, value in agents.items():
            if isinstance(value, dict):
                out.append((key, value))
    return out


def _agent_id(payload):
    profiles = _profiles(payload)
    for key, _ in profiles:
        if key == "openminion":
            return key
    return profiles[0][0] if profiles else "openminion"


# ------------------------------------------------------- package introspection
def _pkg_root():
    import openminion
    return Path(openminion.__file__).resolve().parent


def _walk_values(obj, depth=0):
    if depth > 6:
        return
    yield obj
    if isinstance(obj, dict):
        for value in obj.values():
            for item in _walk_values(value, depth + 1):
                yield item
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            for item in _walk_values(value, depth + 1):
                yield item
    elif hasattr(obj, "__dict__"):
        for value in vars(obj).values():
            for item in _walk_values(value, depth + 1):
                yield item


def _config_accepts(payload):
    try:
        OpenMinionConfig.from_dict(payload)
        return True, "accepted"
    except Exception as exc:  # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


def _mode_applied(payload, mode):
    try:
        cfg = OpenMinionConfig.from_dict(payload)
    except Exception:
        return False
    for value in _walk_values(cfg):
        try:
            if value == mode and isinstance(mode, str):
                return True
        except Exception:
            continue
    return False


def _discover_strict_mode():
    modes = []
    try:
        root = _pkg_root()
        for path in sorted(root.rglob("*.py")):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for lit in re.findall(r"Literal\[([^\]]*)\]", text, re.S):
                if "warn" not in lit:
                    continue
                for name in re.findall(r"['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]", lit):
                    if name not in modes:
                        modes.append(name)
    except Exception as exc:  # noqa: BLE001
        NOTES.append("mode scan failed: %s" % exc)
    soft = {"warn", "off", "none", "allow", "ignore", "permissive", "log",
            "optional", "disabled", "alert"}
    strict = None
    for name in modes:
        if name.lower() not in soft:
            strict = name
            break
    NOTES.append("modes seen=%s strict=%s" % (modes[:6], strict))
    return modes, (strict or "require")


def _apply_mode(payload, mode):
    attempts = []
    top = json.loads(json.dumps(payload))
    holder = top.get("channel_authenticity")
    top["channel_authenticity"] = dict(holder) if isinstance(holder, dict) else {}
    top["channel_authenticity"]["mode"] = mode
    ok, msg = _config_accepts(top)
    if ok and _mode_applied(top, mode):
        NOTES.append("mode applied top-level")
        return top
    attempts.append("top:" + msg)
    per = json.loads(json.dumps(payload))
    for _key, prof in _profiles(per):
        holder = prof.get("channel_authenticity")
        prof["channel_authenticity"] = dict(holder) if isinstance(holder, dict) else {}
        prof["channel_authenticity"]["mode"] = mode
    ok2, msg2 = _config_accepts(per)
    if ok2 and _mode_applied(per, mode):
        NOTES.append("mode applied per-agent")
        return per
    attempts.append("agent:" + msg2)
    NOTES.append("mode NOT applied (%s)" % " | ".join(attempts))
    return payload


# ----------------------------------------------------------- config variants
def prepare(marker, mode=None, tag="x"):
    """Copy the published config and set/remove the agent default_channel."""
    payload = json.loads(json.dumps(BASE["payload"]))
    for key, value in list(payload.items()):
        if not isinstance(value, str) or not value.lower().endswith(".json"):
            continue
        source = Path(BASE["cfg_path"]).parent / value
        if not source.exists():
            continue
        try:
            ext_payload, ext_fmt = _read_payload(source)
            touched = False
            for _key, prof in _profiles(ext_payload):
                if marker is None:
                    if "default_channel" in prof:
                        del prof["default_channel"]
                        touched = True
                else:
                    prof["default_channel"] = marker
                    touched = True
            ext_path = WORK / ("ext-%s-%s" % (tag, source.name))
            _write_payload(ext_path, ext_payload, ext_fmt)
            payload[key] = str(ext_path)
            if touched:
                NOTES.append("external %s rewritten" % key)
        except Exception as exc:  # noqa: BLE001
            NOTES.append("external %s err %s" % (key, exc))
    if marker is None:
        payload.pop("default_channel", None)
    for _key, prof in _profiles(payload):
        if marker is None:
            prof.pop("default_channel", None)
        else:
            prof["default_channel"] = marker
    if mode is not None:
        payload = _apply_mode(payload, mode)
    agent_id = _agent_id(payload)
    suffix = Path(BASE["cfg_path"]).suffix or ".json"
    dest = WORK / ("cfg-%s%s" % (tag, suffix))
    _write_payload(dest, payload, BASE["fmt"])
    return dest, agent_id


# --------------------------------------------------------------- agent runs
def _agent_run(cfg_path, agent_id):
    from openminion import Agent
    with Agent(config_path=str(cfg_path), agent_id=agent_id) as agent:
        return agent.run("hi")


def _no_denial(cfg_path, agent_id):
    try:
        _agent_run(cfg_path, agent_id)
        return True, "run('hi') completed, no RuntimeError"
    except RuntimeError as exc:
        return False, "RuntimeError: %s" % exc
    except Exception as exc:  # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


def _expect_denial(cfg_path, agent_id, expect_mode=None):
    try:
        _agent_run(cfg_path, agent_id)
        return False, "no RuntimeError raised (expected authenticity denial)"
    except RuntimeError as exc:
        msg = str(exc)
        if "authenticity denied" not in msg:
            return False, "RuntimeError (not authenticity): %s" % msg
        if expect_mode and ("mode=%s" % expect_mode) not in msg:
            return False, "denied but mode not applied: %s" % msg
        return True, "denied as expected: %s" % msg
    except Exception as exc:  # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


# ----------------------------------------------------------------- apiruntime
def _find_channel(rt):
    for value in _walk_values(rt):
        if isinstance(value, str) or value is None or isinstance(value, (int, float, bool, list, dict)):
            continue
        continue
    found = []

    def walk(obj, depth):
        if depth > 5:
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == "default_channel":
                    found.append(value)
                else:
                    walk(value, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for value in obj:
                walk(value, depth + 1)
        elif hasattr(obj, "__dict__"):
            for key, value in vars(obj).items():
                if key == "default_channel":
                    found.append(value)
                else:
                    walk(value, depth + 1)

    walk(rt, 0)
    return found[0] if found else None


# --------------------------------------------------------------------- checks
def check_version():
    import openminion
    version = getattr(openminion, "__version__", "unknown")
    ok = version in ("0.1.24", "0.1.25")
    return ok, "openminion==%s" % version


def check_omitted_parser():
    cfg = OpenMinionConfig.from_dict({"agents": {"openminion": {"provider": "echo"}}})
    value = cfg.agents["openminion"].default_channel
    return value == "console", "omitted->%r" % value


def check_omitted_dataclass():
    value = AgentProfileConfig().default_channel
    return value == "console", "dataclass default=%r" % value


def check_explicit_console_cli():
    out = {}
    for marker in ("console", "cli"):
        cfg = OpenMinionConfig.from_dict(
            {"agents": {"openminion": {"provider": "echo", "default_channel": marker}}})
        out[marker] = cfg.agents["openminion"].default_channel
    ok = out == {"console": "console", "cli": "cli"}
    return ok, "console=%r cli=%r" % (out.get("console"), out.get("cli"))


def check_explicit_typed_values():
    kept = {}
    ok = True
    for raw in ("", None, False, 0, [], {}):
        cfg = OpenMinionConfig.from_dict(
            {"agents": {"openminion": {"provider": "echo", "default_channel": raw}}})
        value = cfg.agents["openminion"].default_channel
        kept[repr(raw)] = value
        if repr(value) != repr(raw) or type(value) is not type(raw):
            ok = False
    return ok, "kept: " + " ".join("%s->%r" % (k, kept[k]) for k in kept)


def check_explicit_invalid_string():
    cfg = OpenMinionConfig.from_dict(
        {"agents": {"openminion": {"provider": "echo", "default_channel": "not-a-registered-channel"}}})
    value = cfg.agents["openminion"].default_channel
    return value == "not-a-registered-channel", "unknown kept=%r" % value


def main():
    from scripted_provider import ScriptedProvider, configure_openminion
    with ScriptedProvider(reply="pong") as sp:
        cfg_path = configure_openminion(sp.base_url)
        BASE["cfg_path"] = str(cfg_path)
        BASE["payload"], BASE["fmt"] = _read_payload(cfg_path)
        modes, strict = _discover_strict_mode()

        run("c0", "The release under test is the published openminion 0.1.24/0.1.25 wheel "
            "identified as containing the fix.", check_version)

        run("c1", "An omitted agent.default_channel is parsed as \"console\" by "
            "OpenMinionConfig.from_dict (merged test contract).",
            check_omitted_parser, bug_specific=True)

        run("c2", "The existing dataclass owner AgentProfileConfig defaults an omitted "
            "default_channel to \"console\" (merged test contract).",
            check_omitted_dataclass, bug_specific=True)

        run("c3", "An explicit default_channel of \"console\" or \"cli\" keeps its value.",
            check_explicit_console_cli)

        run("c4", "Explicit empty/invalid default_channel values (\"\", null, false, 0, [], {}) "
            "keep their original typed values.", check_explicit_typed_values)

        run("c5", "An explicit unknown default_channel string keeps its value and is not "
            "rewritten to \"console\".", check_explicit_invalid_string)

        # ---- original programmatic case: omitted default_channel, default mode
        def c6_case():
            path, aid = prepare(None, None, "omit")
            return _no_denial(path, aid)
        run("c6", "The original reproduction - an agent whose config omits default_channel "
            "runs without the RuntimeError \"inbound authenticity denied\".",
            c6_case, bug_specific=True, scope="provider-scripted")

        def c7_case():
            path, aid = prepare("", None, "empty")
            return _expect_denial(path, aid)
        run("c7", "An explicitly empty default_channel is still refused with the "
            "authenticity denial (refusal behaviour unchanged).", c7_case,
            scope="provider-scripted")

        def c8_case():
            path, aid = prepare("", strict, "require")
            return _expect_denial(path, aid, expect_mode=strict)
        run("c8", "With channel_authenticity.mode set to the strict/required mode, an invalid "
            "channel is still denied and the denial reports that mode (enforcement unchanged).",
            c8_case, scope="provider-scripted")

        def c9_case():
            path, aid = prepare(None, strict, "requireomit")
            return _no_denial(path, aid)
        run("c9", "With channel_authenticity.mode set to the strict/required mode, an omitted "
            "default_channel resolves to the trusted console channel and is not denied.",
            c9_case, bug_specific=True, scope="provider-scripted")

        def c10_case():
            from openminion.api import APIRuntime
            path, _aid = prepare(None, None, "api")
            runtime = APIRuntime.from_config_path(str(path))
            try:
                channel = _find_channel(runtime)
            finally:
                try:
                    runtime.close()
                finally:
                    runtime.close()
            return channel == "console", "APIRuntime channel=%r" % channel
        run("c10", "APIRuntime built from a config that omits default_channel resolves the "
            "channel to \"console\" and closes cleanly (twice).", c10_case, bug_specific=True)

        def c11_case():
            from openminion.api import APIRuntime
            path, _aid = prepare(None, None, "api2")
            runtime = APIRuntime.from_config_path(str(path))
            runtime.close()
            runtime.close()
            return True, "APIRuntime close() twice raised no error"
        run("c11", "Runtime cleanup is unchanged: APIRuntime.close() may be called twice "
            "without error.", c11_case)

        run("c12", "An installed-Windows / live-provider qualification (as opposed to the "
            "hosted checks) is required by the acceptance note.",
            lambda: (False, "env-missing: no Windows host and no live provider endpoint in "
                              "this Linux container; only the scripted local endpoint is used"),
            scope="env-missing")

    print("DONE", flush=True)


if __name__ == "__main__":
    main()
