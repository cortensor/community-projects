"""Build, show, write and verify the ``agents.json`` patch for one MCP server."""

from __future__ import annotations

import copy
import difflib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .classify import Classification, needs_override

RULE_MODE = {"allow": "auto", "ask": "ask", "deny": "block"}


@dataclass
class Plan:
    server: str
    command: list[str]
    agent_id: str
    items: list[Classification]


def default_config_path() -> Path:
    home = os.environ.get("OPENMINION_HOME") or str(Path.home())
    return Path(home).expanduser() / ".openminion" / "agents.json"


def load_config_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"config not found: {path}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def pick_agent(cfg: dict[str, Any], requested: str | None) -> str:
    agents = cfg.get("agents") or {}
    if requested:
        if requested not in agents:
            raise ValueError(f"agent '{requested}' is not in the config (known: {', '.join(agents) or 'none'})")
        return requested
    default = cfg.get("default_agent")
    if default in agents:
        return default
    if agents:
        return next(iter(agents))
    raise ValueError("the config has no agents")


def apply_plan(cfg: dict[str, Any], plan: Plan) -> dict[str, Any]:
    """Return a new config dict with the plan applied. Re-running the same plan changes nothing."""
    new = copy.deepcopy(cfg)
    agent = new.setdefault("agents", {}).setdefault(plan.agent_id, {})
    items = plan.items

    # 1. action_policy.rules: exact mcp.<server>.<tool> names. The agent's own action_policy wins over
    #    the top-level one in OpenMinion, so write where the runtime will read.
    holder = agent if isinstance(agent.get("action_policy"), dict) else new
    policy = holder.setdefault("action_policy", {})
    ours = {c.runtime_name for c in items}
    rules = [r for r in policy.get("rules", []) if (r.get("match") or {}).get("tool_name") not in ours]
    for c in items:
        rules.append({"match": {"tool_name": c.runtime_name}, "mode": RULE_MODE[c.action]})
    policy["rules"] = rules

    # 2. runtime.mcp_servers[]: approval gate and risk overrides, so OpenMinion's own gates agree
    runtime = new.setdefault("runtime", {})
    servers = runtime.setdefault("mcp_servers", [])
    gated = sorted(c.remote_name for c in items if c.action in ("ask", "deny"))
    overrides = [
        {"pattern": c.remote_name, "min_scope": c.inferred_scope, "dangerous": c.inferred_dangerous}
        for c in items if needs_override(c)
    ]
    entry = {
        "name": plan.server,
        "enabled": True,
        "transport": "stdio",
        "command": list(plan.command),
        "trusted": True,
        "approval": {"mode": "matching", "tool_patterns": gated, "risk_levels": ["high"]},
        "tool_risk_overrides": overrides,
    }
    for i, existing in enumerate(servers):
        if existing.get("name") == plan.server:
            merged = dict(existing)
            merged.update(entry)
            servers[i] = merged
            break
    else:
        servers.append(entry)

    # 3. agents.<id>.mcp_exposure.exclude_tools: denied tools are not even shown to the model
    exposure = agent.setdefault("mcp_exposure", {})
    denied = {c.runtime_name for c in items if c.action == "deny"}
    kept = [t for t in exposure.get("exclude_tools", []) if t not in ours]
    exposure["exclude_tools"] = kept + sorted(denied)
    if not exposure["exclude_tools"]:
        exposure.pop("exclude_tools")
    if not exposure:
        agent.pop("mcp_exposure")
    return new


def render(cfg: dict[str, Any]) -> str:
    return json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"


def make_diff(old: dict[str, Any], new: dict[str, Any], label: str) -> str:
    return "".join(difflib.unified_diff(
        render(old).splitlines(keepends=True), render(new).splitlines(keepends=True),
        fromfile=f"{label} (current)", tofile=f"{label} (proposed)",
    ))


def backup_and_write(path: Path, new: dict[str, Any]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, backup)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(render(new))
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return backup


def verify(path: Path, plan: Plan) -> list[tuple[bool, str]]:
    """Reload the file through OpenMinion's own config parser and check the plan landed."""
    from openminion.base.config.io import load_config

    results: list[tuple[bool, str]] = []
    home_root = path.parent.parent if path.parent.name == ".openminion" else path.parent
    try:
        cfg = load_config(str(path), home_root=home_root)
    except Exception as exc:
        return [(False, f"OpenMinion could not parse the file: {type(exc).__name__}: {exc}")]
    results.append((True, "OpenMinion parsed the file"))

    agent = cfg.agents.get(plan.agent_id)
    policy = agent.action_policy if agent is not None and agent.action_policy is not None else cfg.action_policy
    by_name = {}
    for r in policy.rules:
        by_name[getattr(r, "tool_name", None) or getattr(getattr(r, "match", None), "tool_name", None)] = r
    for c in plan.items:
        rule = by_name.get(c.runtime_name)
        want = RULE_MODE[c.action]
        got = getattr(rule, "mode", None)
        results.append((got == want, f"rule {c.runtime_name}: expected mode '{want}', parsed '{got}'"))

    server = next((s for s in cfg.runtime.mcp_servers if s.name == plan.server), None)
    results.append((server is not None, f"runtime.mcp_servers contains '{plan.server}'"))
    if server is not None:
        results.append((server.approval.mode == "matching", f"server approval mode is '{server.approval.mode}'"))
        want_over = {c.remote_name for c in plan.items if needs_override(c)}
        got_over = {o.pattern for o in server.tool_risk_overrides}
        results.append((want_over <= got_over, f"tool_risk_overrides cover {sorted(want_over)}"))

    if agent is not None:
        excluded = set(agent.mcp_exposure.exclude_tools)
        want_ex = {c.runtime_name for c in plan.items if c.action == "deny"}
        results.append((want_ex <= excluded, f"mcp_exposure.exclude_tools contains {sorted(want_ex)}"))
    else:
        results.append((False, f"agent '{plan.agent_id}' not found after reload"))
    return results
