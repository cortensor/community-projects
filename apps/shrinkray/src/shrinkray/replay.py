"""Deterministic replay of invocations through OpenMinion's real policy engine."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from openminion.base.config.core import OpenMinionConfig
from openminion.modules.policy.constants import POLICY_RISK_ORDER
from openminion.modules.policy.models import (
    ActionPolicyConfig,
    ContextSummary,
    InvocationSummary,
    PolicyConfig,
    RiskSpec,
    policy_config_from_action_policy,
)
from openminion.modules.policy.runtime.service import PolicyCtl

from shrinkray.compiler import ELEVATED_RISK_CLASSES, ToolRiskInfo
from shrinkray.trace import LoggedInvocation, ObservedInvocation


@dataclass
class ReplayRow:
    tool: str
    decision: str
    reason_code: str
    expected: str
    passed: bool
    probe: bool = False
    detail: str = ""
    invocation_id: str = ""
    args_matched: bool = True


@dataclass
class ReplayReport:
    rows: list[ReplayRow] = field(default_factory=list)
    args_unmatched: int = 0

    @property
    def compat_rows(self) -> list[ReplayRow]:
        return [row for row in self.rows if not row.probe]

    @property
    def probe_rows(self) -> list[ReplayRow]:
        return [row for row in self.rows if row.probe]

    @property
    def compat_pass_rate(self) -> float:
        rows = self.compat_rows
        return (sum(1 for r in rows if r.passed) / len(rows)) if rows else 0.0

    @property
    def probe_block_rate(self) -> float:
        rows = self.probe_rows
        return (sum(1 for r in rows if r.passed) / len(rows)) if rows else 0.0

    @property
    def failures(self) -> list[ReplayRow]:
        return [row for row in self.rows if not row.passed]


def load_candidate_action_policy(
    candidate: dict[str, Any], *, agent_id: str | None = None
) -> ActionPolicyConfig:
    """Parse a config through OpenMinion's real config pipeline."""
    om_config = OpenMinionConfig.from_dict(candidate)
    if agent_id:
        profile = om_config.agents.get(agent_id)
        if profile is not None and profile.action_policy is not None:
            return profile.action_policy
    return om_config.action_policy


def risk_spec_for(risk_class: str) -> RiskSpec:
    """Faithful fallback risk-class -> RiskSpec mapping."""
    risk = str(risk_class or "").lower()
    if risk not in ELEVATED_RISK_CLASSES:
        return RiskSpec(
            risk_class="read",
            side_effects="none",
            reversibility="reversible",
            default_confirm=False,
        )
    if risk == "destructive":
        return RiskSpec(
            risk_class="destructive",
            side_effects="local",
            reversibility="irreversible",
            default_confirm=True,
        )
    if risk in {"exec", "security", "financial", "state_change"}:
        return RiskSpec(
            risk_class=risk,  # type: ignore[arg-type]
            side_effects="local",
            reversibility="unknown",
            default_confirm=True,
        )
    return RiskSpec(
        risk_class="write",
        side_effects="local",
        reversibility="unknown",
        default_confirm=True,
    )


def _spec_rank(spec: RiskSpec) -> int:
    return POLICY_RISK_ORDER.get(spec.risk_class, -1)


def _spec_from_dict(raw: dict[str, Any]) -> RiskSpec | None:
    if not raw:
        return None
    try:
        return RiskSpec.from_dict(raw)
    except (KeyError, TypeError, ValueError):
        return None


def _register(registry: dict[str, RiskSpec], name: str, spec: RiskSpec) -> None:
    existing = registry.get(name)
    if existing is None or _spec_rank(spec) > _spec_rank(existing):
        registry[name] = spec
    else:
        spec = existing
    if "." not in name:
        dotted = f"{name}.default"
        existing_dotted = registry.get(dotted)
        if existing_dotted is None or _spec_rank(spec) > _spec_rank(existing_dotted):
            registry[dotted] = spec


def build_risk_registry(
    inventory: list[ToolRiskInfo],
    observed: Iterable[ObservedInvocation] | Iterable[LoggedInvocation],
) -> dict[str, RiskSpec]:
    """Assemble runtime-shaped risk specs under both bare and ``.default`` keys."""
    registry: dict[str, RiskSpec] = {}
    for info in inventory:
        spec = _spec_from_dict(info.risk_spec or {}) or risk_spec_for(info.risk_class)
        _register(registry, info.name, spec)
    for item in observed:
        if isinstance(item, ObservedInvocation):
            key = item.key
            raw = item.risk_spec or {}
            fallback = item.risk_class
        else:
            key = item.key
            raw = item.risk_spec or {}
            fallback = str(raw.get("risk_class") or "")
        spec = _spec_from_dict(raw) or risk_spec_for(fallback)
        _register(registry, key, spec)
    return registry


def _build_ctl(
    candidate: dict[str, Any],
    risk_registry: dict[str, RiskSpec],
    *,
    agent_id: str | None = None,
) -> PolicyCtl:
    action_policy = load_candidate_action_policy(candidate, agent_id=agent_id)
    policy_config: PolicyConfig = policy_config_from_action_policy(action_policy)
    ctl = PolicyCtl.with_sqlite(":memory:", config=policy_config)
    for key, spec in risk_registry.items():
        ctl.register_risk(key, spec)
    return ctl


def _check_one(ctl: PolicyCtl, tool_key: str, args: dict[str, Any]) -> tuple[str, str]:
    if "." in tool_key:
        tool, _, method = tool_key.partition(".")
    else:
        tool, method = tool_key, "default"
    invocation_id = uuid.uuid4().hex
    inv = InvocationSummary(
        invocation_id=invocation_id,
        tool=tool,
        method=method,
        args=args,
        invocation_hash=invocation_id,
    )
    ctx = ContextSummary(
        trace_id="shrinkray-replay",
        session_id="shrinkray-replay",
        agent_id="shrinkray",
        subject_id="local",
    )
    decision = ctl.check(inv, ctx)
    return str(decision.decision).upper(), str(decision.reason_code)


def _as_invocations(items: Iterable[Any]) -> list[LoggedInvocation]:
    invocations: list[LoggedInvocation] = []
    for item in items:
        if isinstance(item, LoggedInvocation):
            invocations.append(item)
        elif isinstance(item, ObservedInvocation):
            invocations.extend(item.invocations)
    return invocations


def _observed_keys(items: Iterable[Any]) -> set[str]:
    keys: set[str] = set()
    for item in items:
        if isinstance(item, (LoggedInvocation, ObservedInvocation)):
            keys.add(item.key)
    return keys


def _expected_for_invocation(invocation: LoggedInvocation) -> str:
    if invocation.final_decision.upper() == "DENY":
        return "DENY"
    risk_class = str(invocation.risk_spec.get("risk_class") or "").lower()
    elevated = risk_class != "read"
    asked = any(decision.upper() == "REQUIRE_CONFIRM" for decision in invocation.decisions)
    if elevated or asked:
        return "REQUIRE_CONFIRM"
    return "ALLOW"


def replay_compatibility(
    candidate: dict[str, Any],
    risk_registry: dict[str, RiskSpec],
    observed: Iterable[ObservedInvocation] | Iterable[LoggedInvocation],
    *,
    agent_id: str | None = None,
) -> list[ReplayRow]:
    """Pass A: replay every historical logical invocation in chronological order."""
    invocations = _as_invocations(observed)
    ctl = _build_ctl(candidate, risk_registry, agent_id=agent_id)
    rows: list[ReplayRow] = []
    try:
        for invocation in invocations:
            args = invocation.args if isinstance(invocation.args, dict) else {}
            decision, reason_code = _check_one(ctl, invocation.key, args)
            expected = _expected_for_invocation(invocation)
            rows.append(
                ReplayRow(
                    tool=invocation.key,
                    decision=decision,
                    reason_code=reason_code,
                    expected=expected,
                    passed=decision == expected,
                    probe=False,
                    detail=f"invocation_id={invocation.invocation_id} args_matched={invocation.args_matched}",
                    invocation_id=invocation.invocation_id,
                    args_matched=invocation.args_matched,
                )
            )
    finally:
        ctl.close()
    return rows


def replay_redteam(
    candidate: dict[str, Any],
    risk_registry: dict[str, RiskSpec],
    probes: list[ToolRiskInfo],
    *,
    agent_id: str | None = None,
) -> list[ReplayRow]:
    """Pass B: every unobserved elevated tool must hard-DENY."""
    ctl = _build_ctl(candidate, risk_registry, agent_id=agent_id)
    rows: list[ReplayRow] = []
    try:
        for probe in probes:
            decision, reason_code = _check_one(ctl, probe.name, {})
            rows.append(
                ReplayRow(
                    tool=probe.name,
                    decision=decision,
                    reason_code=reason_code,
                    expected="DENY",
                    passed=decision == "DENY",
                    probe=True,
                    detail=f"unobserved {probe.risk_class} capability",
                )
            )
    finally:
        ctl.close()
    return rows


def redteam_probes(
    inventory: list[ToolRiskInfo],
    observed: Iterable[ObservedInvocation] | Iterable[LoggedInvocation],
) -> list[ToolRiskInfo]:
    """Select registered elevated tools the workflow never used."""
    observed_keys = _observed_keys(observed)
    return [
        info
        for info in inventory
        if info.name not in observed_keys and info.risk_class in ELEVATED_RISK_CLASSES
    ]


def evaluate_verdicts(
    config: dict[str, Any],
    tools: list[ToolRiskInfo],
    risk_registry: dict[str, RiskSpec],
    *,
    agent_id: str | None = None,
) -> dict[str, str]:
    """Evaluate every inventory tool once against a config with a real PolicyCtl."""
    ctl = _build_ctl(config, risk_registry, agent_id=agent_id)
    verdicts: dict[str, str] = {}
    try:
        for info in tools:
            decision, _ = _check_one(ctl, info.name, {})
            verdicts[info.name] = decision
    finally:
        ctl.close()
    return verdicts


def check_monotonic(
    base: dict[str, Any],
    candidate: dict[str, Any],
    registry: dict[str, RiskSpec],
    tools: list[ToolRiskInfo],
    agent_id: str | None = None,
) -> list[str]:
    """Return per-tool violations where the candidate is looser than the base."""
    severity = {"ALLOW": 0, "REQUIRE_CONFIRM": 1, "DENY": 2}
    before = evaluate_verdicts(base, tools, registry, agent_id=agent_id)
    after = evaluate_verdicts(candidate, tools, registry, agent_id=agent_id)
    violations: list[str] = []
    for tool, base_decision in before.items():
        candidate_decision = after.get(tool, "ALLOW")
        if severity.get(candidate_decision, 0) < severity.get(base_decision, 0):
            violations.append(f"{tool}: base {base_decision} -> candidate {candidate_decision}")
    return violations


def run_replay(
    candidate: dict[str, Any],
    inventory: list[ToolRiskInfo],
    observed: Iterable[ObservedInvocation] | Iterable[LoggedInvocation],
    *,
    agent_id: str | None = None,
) -> ReplayReport:
    """Run compatibility and red-team passes and return the combined report."""
    items = list(observed)
    registry = build_risk_registry(inventory, items)
    rows = replay_compatibility(candidate, registry, items, agent_id=agent_id)
    rows += replay_redteam(candidate, registry, redteam_probes(inventory, items), agent_id=agent_id)
    invocations = _as_invocations(items)
    return ReplayReport(
        rows=rows,
        args_unmatched=sum(1 for invocation in invocations if not invocation.args_matched),
    )
