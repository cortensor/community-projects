"""Deterministic, monotonic least-privilege action-policy compiler."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from openminion.modules.policy.constants import POLICY_RISK_ORDER

from shrinkray.trace import ObservedInvocation

ELEVATED_RISK_CLASSES = frozenset(
    {"write", "state_change", "exec", "security", "financial", "destructive"}
)

_INVALID_TOOL_TOKENS = ("*", "?", "[", "]")
_MODE_SEVERITY = {"auto": 0, "ask": 1, "block": 2}


@dataclass
class ToolRiskInfo:
    """One tool known to the agent, with the risk class OpenMinion assigns it."""

    name: str
    risk_class: str = "write"
    risk_spec: dict[str, Any] | None = None


@dataclass
class RuleSpec:
    tool_name: str
    mode: str
    rationale: str
    min_risk_class: str = ""


@dataclass
class CompileResult:
    candidate: dict[str, Any]
    rules: list[RuleSpec]
    rationale: list[str]
    stats: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


def valid_exact_tool_name(name: str) -> bool:
    """Mirror OpenMinion's parser constraint: exact names only, no glob tokens."""
    return bool(name.strip()) and not any(tok in name for tok in _INVALID_TOOL_TOKENS)


def _canonical_rule_shape(tool_name: str, mode: str, min_risk_class: str = "") -> dict[str, Any]:
    return {"match": {"tool_name": tool_name, "min_risk_class": min_risk_class}, "mode": mode}


def _risk_rank(risk_class: str) -> int:
    return POLICY_RISK_ORDER.get(str(risk_class or "").lower(), -1)


def _known_risk(risk_class: str) -> str:
    risk = str(risk_class or "").strip().lower()
    return risk if risk in POLICY_RISK_ORDER else ""


def _inventory_risk(info: ToolRiskInfo) -> str:
    if isinstance(info.risk_spec, dict):
        spec_risk = _known_risk(str(info.risk_spec.get("risk_class") or ""))
        if spec_risk:
            return spec_risk
    return _known_risk(info.risk_class)


def _risk_for_key(
    key: str,
    inventory_by_key: dict[str, ToolRiskInfo],
    observed_by_key: dict[str, ObservedInvocation],
    warnings: list[str],
) -> str:
    info = inventory_by_key.get(key)
    obs = observed_by_key.get(key)
    inventory_risk = _inventory_risk(info) if info else ""
    observed_risk = _known_risk(obs.risk_class if obs else "")
    if inventory_risk and observed_risk and inventory_risk != observed_risk:
        warnings.append(
            f"risk mismatch for {key}: inventory={inventory_risk}, observed={observed_risk}; using higher severity"
        )
    known = [risk for risk in (inventory_risk, observed_risk) if risk]
    if known:
        return max(known, key=lambda risk: POLICY_RISK_ORDER[risk])
    if (info is not None and not inventory_risk) or (obs is not None and not observed_risk):
        warnings.append(f"risk class for {key} is empty or unknown; treating it as elevated")
    return "write"


def synthesize_rules(
    inventory: list[ToolRiskInfo],
    observed: list[ObservedInvocation],
    *,
    strict_reads: bool = False,
) -> tuple[list[RuleSpec], list[str]]:
    """Map every valid known tool to the least-privilege rule the trace justifies."""
    warnings: list[str] = []
    observed_by_key: dict[str, ObservedInvocation] = {}
    for obs in observed:
        if valid_exact_tool_name(obs.key):
            observed_by_key[obs.key] = obs
        else:
            warnings.append(f"observed tool {obs.key!r} is not a valid exact rule target; skipped")

    inventory_by_key: dict[str, ToolRiskInfo] = {}
    for info in inventory:
        if valid_exact_tool_name(info.name):
            inventory_by_key.setdefault(info.name, info)
        else:
            warnings.append(f"inventory tool {info.name!r} is not a valid exact rule target; skipped")

    all_keys = sorted(set(inventory_by_key) | set(observed_by_key))
    rules: list[RuleSpec] = []
    for key in all_keys:
        obs = observed_by_key.get(key)
        risk_class = _risk_for_key(key, inventory_by_key, observed_by_key, warnings)
        elevated = risk_class in ELEVATED_RISK_CLASSES

        if obs is not None and obs.decisions:
            deny_count = sum(1 for decision in obs.decisions if decision.upper() == "DENY")
            if deny_count * 2 > len(obs.decisions):
                rules.append(
                    RuleSpec(
                        tool_name=key,
                        mode="block",
                        rationale=(
                            f"observed {obs.count}x but majority DENIED under the base policy; "
                            "keeping it blocked preserves the existing boundary"
                        ),
                    )
                )
                continue

        if obs is not None:
            if elevated:
                rules.append(
                    RuleSpec(
                        tool_name=key,
                        mode="ask",
                        rationale=(
                            f"workflow invoked it {obs.count}x with risk class "
                            f"{risk_class!r}; required but human-gated"
                        ),
                    )
                )
            else:
                rules.append(
                    RuleSpec(
                        tool_name=key,
                        mode="auto",
                        rationale=(
                            f"workflow invoked it {obs.count}x as read-only; "
                            "explicitly part of the sanctioned read surface"
                        ),
                    )
                )
            continue

        if elevated:
            rules.append(
                RuleSpec(
                    tool_name=key,
                    mode="block",
                    rationale=(
                        f"registered with risk class {risk_class!r} but never invoked "
                        "by the workflow; unobserved elevated capability is pure attack surface"
                    ),
                )
            )
        elif strict_reads:
            rules.append(
                RuleSpec(
                    tool_name=key,
                    mode="block",
                    rationale="read-only but unobserved; strict mode blocks it too",
                )
            )
    return rules, warnings


def tighten_tool_policy(
    base_tool_policy: dict[str, Any],
    observed: list[ObservedInvocation],
    *,
    margin: float = 0.5,
    floor: int = 2,
) -> tuple[dict[str, Any], list[str]]:
    """Shrink per-run/per-tool call budgets to observed reality plus margin."""
    rationale: list[str] = []
    policy = dict(base_tool_policy or {})

    total_calls = sum(obs.count for obs in observed)
    per_tool_max = max((obs.count for obs in observed), default=0)

    if total_calls:
        run_cap = max(floor, int(total_calls * (1 + margin)) + 1)
        current_run = int(policy.get("max_calls_per_run") or 0)
        if not current_run or run_cap < current_run:
            rationale.append(
                f"max_calls_per_run {current_run or 'unset'} -> {run_cap} "
                f"(observed {total_calls} calls + {int(margin * 100)}% margin)"
            )
            policy["max_calls_per_run"] = run_cap

    if per_tool_max:
        tool_cap = max(1, int(per_tool_max * (1 + margin)) + 1)
        current_tool = int(policy.get("max_calls_per_tool") or 0)
        if not current_tool or tool_cap < current_tool:
            rationale.append(
                f"max_calls_per_tool {current_tool or 'unset'} -> {tool_cap} "
                f"(busiest single tool ran {per_tool_max}x + margin)"
            )
            policy["max_calls_per_tool"] = tool_cap

    return policy, rationale


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``patch`` into a copy of ``base``."""
    merged = copy.deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def base_action_policy_dict(base_config: dict[str, Any], agent_id: str | None = None) -> dict[str, Any]:
    root = base_config.get("action_policy") if isinstance(base_config.get("action_policy"), dict) else {}
    if agent_id:
        agents = base_config.get("agents") if isinstance(base_config.get("agents"), dict) else {}
        profile = agents.get(agent_id) if isinstance(agents.get(agent_id), dict) else {}
        scoped = profile.get("action_policy") if isinstance(profile.get("action_policy"), dict) else None
        if scoped is not None:
            return copy.deepcopy(scoped)
    return copy.deepcopy(root)


def _raw_rule_parts(raw: Any) -> tuple[str, str, str] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("match"), dict):
        return None
    match = raw["match"]
    tool_name = str(match.get("tool_name") or "").strip()
    min_risk = str(match.get("min_risk_class") or "").strip().lower()
    mode = str(raw.get("mode") or "").strip().lower()
    if not tool_name or mode not in _MODE_SEVERITY or not valid_exact_tool_name(tool_name):
        return None
    return tool_name, min_risk, mode


def _merge_base_rules(
    synthesized: list[RuleSpec],
    base_action_policy: dict[str, Any],
    warnings: list[str],
) -> list[RuleSpec]:
    synth_by_tool = {rule.tool_name: rule for rule in synthesized if not rule.min_risk_class}
    exact_base: dict[str, RuleSpec] = {}
    risk_scoped: list[RuleSpec] = []
    for raw in base_action_policy.get("rules") or []:
        parts = _raw_rule_parts(raw)
        if parts is None:
            warnings.append("ignored malformed base action-policy rule")
            continue
        tool_name, min_risk, mode = parts
        if min_risk:
            risk_scoped.append(
                RuleSpec(tool_name=tool_name, mode=mode, min_risk_class=min_risk, rationale="preserved base risk-scoped rule")
            )
            continue
        existing = exact_base.get(tool_name)
        base_rule = RuleSpec(tool_name=tool_name, mode=mode, rationale="preserved base exact-tool rule")
        if existing is None or _MODE_SEVERITY[mode] > _MODE_SEVERITY[existing.mode]:
            exact_base[tool_name] = base_rule

    merged: list[RuleSpec] = []
    for tool_name in sorted(set(synth_by_tool) | set(exact_base)):
        synth = synth_by_tool.get(tool_name)
        base = exact_base.get(tool_name)
        if synth is None:
            merged.append(base)  # type: ignore[arg-type]
            continue
        if base is None:
            merged.append(synth)
            continue
        if _MODE_SEVERITY[base.mode] > _MODE_SEVERITY[synth.mode]:
            merged.append(
                RuleSpec(
                    tool_name=tool_name,
                    mode=base.mode,
                    rationale=f"preserved stricter base {base.mode} restriction; observed workflow would otherwise loosen it",
                )
            )
        else:
            merged.append(synth)
    merged.extend(risk_scoped)
    return merged


def _build_action_policy(
    base_action_policy: dict[str, Any], rules: list[RuleSpec], *, strict_reads: bool
) -> dict[str, Any]:
    policy = copy.deepcopy(base_action_policy)
    base_allow = bool(policy.get("allow_read_only_without_prompt", True))
    policy["mode"] = "ask"
    policy["default_action"] = "require_confirm"
    policy["allow_read_only_without_prompt"] = base_allow and not strict_reads
    policy["rules"] = [
        _canonical_rule_shape(rule.tool_name, rule.mode, rule.min_risk_class) for rule in rules
    ]
    return policy


def _build_candidate(
    base_config: dict[str, Any],
    action_policy: dict[str, Any],
    tool_policy: dict[str, Any],
    agent_id: str | None,
) -> dict[str, Any]:
    patch: dict[str, Any] = {"security": {"tool_policy": tool_policy}}
    if agent_id:
        patch["agents"] = {agent_id: {"action_policy": action_policy}}
    else:
        patch["action_policy"] = action_policy
    return deep_merge(base_config, patch)


def _upgrade_rule(rules: list[RuleSpec], tool_name: str) -> bool:
    for rule in rules:
        if rule.tool_name == tool_name and not rule.min_risk_class:
            if rule.mode == "auto":
                rule.mode = "ask"
                rule.rationale = "upgraded to ask by monotonicity enforcement"
                return True
            if rule.mode == "ask":
                rule.mode = "block"
                rule.rationale = "upgraded to block by monotonicity enforcement"
                return True
            return False
    insertion = len(rules)
    for index, rule in enumerate(rules):
        if rule.min_risk_class:
            insertion = index
            break
    rules.insert(
        insertion,
        RuleSpec(tool_name=tool_name, mode="ask", rationale="added by monotonicity enforcement"),
    )
    exact = sorted((rule for rule in rules if not rule.min_risk_class), key=lambda rule: rule.tool_name)
    scoped = [rule for rule in rules if rule.min_risk_class]
    rules[:] = exact + scoped
    return True


def compile_policy(
    *,
    base_config: dict[str, Any],
    inventory: list[ToolRiskInfo],
    observed: list[ObservedInvocation],
    agent_id: str | None = None,
    strict_reads: bool = False,
    margin: float = 0.5,
) -> CompileResult:
    """Produce a hardened candidate that never loosens the base policy."""
    synthesized, warnings = synthesize_rules(inventory, observed, strict_reads=strict_reads)
    base_policy = base_action_policy_dict(base_config, agent_id)
    rules = _merge_base_rules(synthesized, base_policy, warnings)

    base_tool_policy = (
        base_config.get("security", {}).get("tool_policy", {})
        if isinstance(base_config.get("security"), dict)
        else {}
    )
    tool_policy, budget_rationale = tighten_tool_policy(base_tool_policy, observed, margin=margin)

    # Local import: replay imports compiler types, so importing at module scope would cycle.
    from shrinkray.replay import build_risk_registry, check_monotonic

    registry = build_risk_registry(inventory, observed)
    valid_inventory = [info for info in inventory if valid_exact_tool_name(info.name)]
    candidate: dict[str, Any] = {}
    monotonic_violations: list[str] = []
    for _ in range(max(4, len(valid_inventory) * 2 + 2)):
        action_policy = _build_action_policy(base_policy, rules, strict_reads=strict_reads)
        candidate = _build_candidate(base_config, action_policy, tool_policy, agent_id)
        monotonic_violations = check_monotonic(
            base_config, candidate, registry, valid_inventory, agent_id
        )
        if not monotonic_violations:
            break
        changed = False
        for violation in monotonic_violations:
            tool_name = violation.split(":", 1)[0]
            if _upgrade_rule(rules, tool_name):
                changed = True
                warnings.append(f"monotonicity upgrade for {tool_name}: candidate was looser than base")
        if not changed:
            break
    if monotonic_violations:
        raise ValueError(
            "candidate is not monotonic versus base: " + "; ".join(monotonic_violations)
        )

    auto = sum(1 for rule in rules if rule.mode == "auto" and not rule.min_risk_class)
    ask = sum(1 for rule in rules if rule.mode == "ask" and not rule.min_risk_class)
    blocked = sum(1 for rule in rules if rule.mode == "block" and not rule.min_risk_class)
    total_tools = len({info.name for info in inventory} | {obs.key for obs in observed})

    rationale = [
        "policy mode -> ask with default_action=require_confirm",
        f"{auto} read-only tool(s) auto-approved (observed in workflow)",
        f"{ask} elevated tool(s) kept behind human approval",
        f"{blocked} unobserved/denied tool(s) blocked outright",
        *budget_rationale,
    ]
    stats = {
        "total_tools": total_tools,
        "rules": len(rules),
        "auto": auto,
        "ask": ask,
        "block": blocked,
        "observed_invocations": sum(obs.count for obs in observed),
        "observed_tools": len({obs.key for obs in observed}),
    }
    return CompileResult(
        candidate=candidate,
        rules=rules,
        rationale=rationale,
        stats=stats,
        warnings=warnings,
    )
