"""OpenMinion @tool definitions, Cortensor blueprints, and live runtime activation checks."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import types
from typing import Any, Union, get_args, get_origin

from openminion import APIRuntime, OpenMinionConfig, tool
from openminion.base.config import AgentProfileConfig
from openminion.services.runtime.plugins.discovery import (
    discover_plugin_manifests,
    load_plugin_instance,
    load_plugin_module,
)

from minion_forge.safety import (
    _is_tool_decorator,
    inspect_generated_plugin_source,
    inspect_generated_test_source,
)

TRUSTED_TEST_HARNESS_HEADER = "# MINIONFORGE_TRUSTED_TEST_HARNESS"


def slugify_plugin_name(goal: str) -> str:
    """Derive a safe snake_case plugin module alias from a builder goal."""
    tokens = re.findall(r"[a-zA-Z0-9]+", goal.lower())
    filtered = [
        t
        for t in tokens
        if t not in {"build", "a", "an", "the", "create", "for", "and", "plugin", "openminion"}
    ]
    stem = "_".join((filtered or tokens or ["cortensor_tool"])[:4])
    if not stem or not stem[0].isalpha():
        stem = f"mf_{stem or 'tool'}"
    return stem[:40]


def _class_name_for_slug(slug: str) -> str:
    return "".join(part.capitalize() for part in slug.split("_") if part) + "Plugin"


def _sanitize_goal_literal(goal: str) -> str:
    """Collapse newlines and triple-quotes before embedding user goal into docstrings."""
    cleaned = " ".join(str(goal or "").splitlines()).replace('"""', '"').strip()
    return cleaned[:200] or "Cortensor OpenMinion plugin"


def _build_sanitized_subprocess_env() -> dict[str, str]:
    """Build a minimal environment for running generated plugin pytest suites without API keys."""
    safe_keys = (
        "SYSTEMROOT",
        "COMSPEC",
        "WINDIR",
        "TEMP",
        "TMP",
        "PATHEXT",
        "PATH",
        "HOME",
        "USERPROFILE",
        "LANG",
        "LC_ALL",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
        "VIRTUAL_ENV",
    )
    sanitized: dict[str, str] = {}
    for key in safe_keys:
        val = os.environ.get(key)
        if val is not None:
            sanitized[key] = val
    return sanitized


def _render_health_blueprint(slug: str, goal: str, class_name: str) -> tuple[str, str]:
    safe_goal = _sanitize_goal_literal(goal)
    plugin_py = f'''"""OpenMinion 0.1 local manifest plugin for: {safe_goal}"""

from __future__ import annotations

import math
from typing import Any

from openminion.tools import Plugin, build_registrar, tool


@tool(name="plugin.{slug}.evaluate_node_health", min_scope="READ_ONLY", idempotent=True)
def evaluate_node_health(latencies_ms: list[float], error_count: int = 0) -> dict[str, Any]:
    """Compute p50/p95 latency and Cortensor node health status from latency samples."""
    if not latencies_ms:
        return {{"status": "no_data", "sample_count": 0, "p50_ms": None, "p95_ms": None, "error_rate": 0.0}}
    ordered = sorted(float(v) for v in latencies_ms)
    n = len(ordered)
    p50 = ordered[int(0.50 * (n - 1))]
    p95 = ordered[min(n - 1, math.ceil(0.95 * n) - 1)]
    error_rate = round(max(0, error_count) / n, 4)
    healthy = p95 < 2500.0 and error_rate <= 0.05
    return {{
        "status": "healthy" if healthy else "degraded",
        "sample_count": n,
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "error_rate": error_rate,
    }}


class {class_name}(Plugin):
    """Cortensor node health monitor plugin."""

    name = "{slug}"


REGISTRAR = build_registrar(evaluate_node_health.tool_family_spec(module_id="{slug}", min_scope_default="READ_ONLY"))
'''
    test_py = f'''{TRUSTED_TEST_HARNESS_HEADER}
"""Verification tests for forged plugin `{slug}`."""

import math
from pathlib import Path
from openminion.services.runtime.plugins.discovery import discover_plugin_manifests, load_plugin_instance, load_plugin_module

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_discovery_and_checksum() -> None:
    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)
    assert len(discovered) == 1
    assert discovered[0].manifest.contract_version == "1"
    assert discovered[0].manifest.id == "{slug}"
    instance = load_plugin_instance(discovered[0])
    assert instance.name == "{slug}"
    module = load_plugin_module(discovered[0])
    assert hasattr(module, "REGISTRAR")


def test_evaluate_node_health_healthy_and_degraded() -> None:
    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)
    module = load_plugin_module(discovered[0])
    healthy = module.evaluate_node_health([120.0, 240.0, 310.0, 480.0], error_count=0)
    assert healthy["status"] == "healthy"
    assert healthy["p95_ms"] == 480.0
    degraded = module.evaluate_node_health([500.0, 3100.0], error_count=1)
    assert degraded["status"] == "degraded"
    assert math.isclose(degraded["error_rate"], 0.5)
    empty = module.evaluate_node_health([], error_count=0)
    assert empty["status"] == "no_data"
    assert empty["p95_ms"] is None
    assert empty["sample_count"] == 0
    single = module.evaluate_node_health([120.0], error_count=0)
    assert single["p95_ms"] == 120.0
'''
    return plugin_py, test_py


def _render_poi_blueprint(slug: str, goal: str, class_name: str) -> tuple[str, str]:
    safe_goal = _sanitize_goal_literal(goal)
    plugin_py = f'''"""OpenMinion 0.1 local manifest plugin for: {safe_goal}"""

from __future__ import annotations

from collections import Counter
from typing import Any

from openminion.tools import Plugin, build_registrar, tool


@tool(name="plugin.{slug}.score_poi_consensus", min_scope="READ_ONLY", idempotent=True)
def score_poi_consensus(node_outputs: list[str], quorum_ratio: float = 0.67) -> dict[str, Any]:
    """Evaluate multi-node Proof-of-Inference agreement and flag dissenting nodes."""
    cleaned = [str(item).strip() for item in node_outputs if str(item).strip()]
    if not cleaned:
        return {{"consensus_reached": False, "majority_answer": "", "agreement_ratio": 0.0, "node_count": 0, "dissent_count": 0}}
    counts = Counter(cleaned)
    majority_answer, majority_votes = counts.most_common(1)[0]
    ratio = round(majority_votes / len(cleaned), 4)
    return {{
        "consensus_reached": ratio >= quorum_ratio,
        "majority_answer": majority_answer,
        "agreement_ratio": ratio,
        "node_count": len(cleaned),
        "dissent_count": len(cleaned) - majority_votes,
    }}


class {class_name}(Plugin):
    """Cortensor Proof-of-Inference consensus scoring plugin."""

    name = "{slug}"


REGISTRAR = build_registrar(score_poi_consensus.tool_family_spec(module_id="{slug}", min_scope_default="READ_ONLY"))
'''
    test_py = f'''{TRUSTED_TEST_HARNESS_HEADER}
"""Verification tests for forged plugin `{slug}`."""

from pathlib import Path
from openminion.services.runtime.plugins.discovery import discover_plugin_manifests, load_plugin_instance, load_plugin_module

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_discovery_and_checksum() -> None:
    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)
    assert len(discovered) == 1
    assert discovered[0].manifest.id == "{slug}"
    assert load_plugin_instance(discovered[0]).name == "{slug}"
    assert hasattr(load_plugin_module(discovered[0]), "REGISTRAR")


def test_poi_consensus_quorum_and_split() -> None:
    module = load_plugin_module(discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)[0])
    ok = module.score_poi_consensus(["42", "42", "42", "41"], quorum_ratio=0.67)
    assert ok["consensus_reached"] is True
    assert ok["majority_answer"] == "42"
    assert ok["node_count"] == 4
    assert ok["dissent_count"] == 1
    split = module.score_poi_consensus(["A", "B", "C"], quorum_ratio=0.67)
    assert split["consensus_reached"] is False
    assert split["dissent_count"] == 2
    empty = module.score_poi_consensus([], quorum_ratio=0.67)
    assert empty["consensus_reached"] is False
    assert empty["majority_answer"] == ""
    assert empty["agreement_ratio"] == 0.0
    assert empty["node_count"] == 0
    assert empty["dissent_count"] == 0
    blank = module.score_poi_consensus(["  ", ""], quorum_ratio=0.67)
    assert blank["consensus_reached"] is False
    assert blank["node_count"] == 0
    assert blank["dissent_count"] == 0
    single = module.score_poi_consensus(["42"], quorum_ratio=0.67)
    assert single["consensus_reached"] is True
    assert single["agreement_ratio"] == 1.0
    assert single["node_count"] == 1
    assert single["dissent_count"] == 0
    padded = module.score_poi_consensus([" 42 ", "42", " 42"], quorum_ratio=0.67)
    assert padded["consensus_reached"] is True
    assert padded["agreement_ratio"] == 1.0
    assert padded["node_count"] == 3
    strict = module.score_poi_consensus(["42", "42", "42", "41"], quorum_ratio=1.0)
    assert strict["consensus_reached"] is False
'''
    return plugin_py, test_py


def _render_budget_blueprint(slug: str, goal: str, class_name: str) -> tuple[str, str]:
    safe_goal = _sanitize_goal_literal(goal)
    plugin_py = f'''"""OpenMinion 0.1 local manifest plugin for: {safe_goal}"""

from __future__ import annotations

from typing import Any

from openminion.tools import Plugin, build_registrar, tool


@tool(name="plugin.{slug}.plan_router_budget", min_scope="READ_ONLY", idempotent=True)
def plan_router_budget(
    per_hop_latency_ms: float,
    llm_calls_per_turn: int = 8,
    max_turn_budget_ms: float = 120000.0,
) -> dict[str, Any]:
    """Calculate safe Cortensor router timeout and retry headroom for multi-call agent turns."""
    calls = max(1, int(llm_calls_per_turn))
    projected_ms = round(max(0.0, float(per_hop_latency_ms)) * calls, 2)
    within_budget = projected_ms <= float(max_turn_budget_ms)
    recommended_timeout_s = max(30, int((projected_ms * 1.5) / 1000.0) + 1)
    return {{
        "projected_turn_ms": projected_ms,
        "within_budget": within_budget,
        "recommended_timeout_seconds": recommended_timeout_s,
        "llm_calls_per_turn": calls,
    }}


class {class_name}(Plugin):
    """Cortensor router SLA & timeout budget planner plugin."""

    name = "{slug}"


REGISTRAR = build_registrar(plan_router_budget.tool_family_spec(module_id="{slug}", min_scope_default="READ_ONLY"))
'''
    test_py = f'''{TRUSTED_TEST_HARNESS_HEADER}
"""Verification tests for forged plugin `{slug}`."""

from pathlib import Path
from openminion.services.runtime.plugins.discovery import discover_plugin_manifests, load_plugin_instance, load_plugin_module

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def test_manifest_discovery_and_checksum() -> None:
    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)
    assert len(discovered) == 1
    assert discovered[0].manifest.id == "{slug}"
    assert load_plugin_instance(discovered[0]).name == "{slug}"
    assert hasattr(load_plugin_module(discovered[0]), "REGISTRAR")


def test_router_budget_within_and_exceeded() -> None:
    module = load_plugin_module(discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)[0])
    ok = module.plan_router_budget(3000.0, llm_calls_per_turn=8, max_turn_budget_ms=60000.0)
    assert ok["within_budget"] is True
    assert ok["projected_turn_ms"] == 24000.0
    over = module.plan_router_budget(20000.0, llm_calls_per_turn=8, max_turn_budget_ms=60000.0)
    assert over["within_budget"] is False
    exact = module.plan_router_budget(7500.0, llm_calls_per_turn=8, max_turn_budget_ms=60000.0)
    assert exact["within_budget"] is True
    assert exact["projected_turn_ms"] == 60000.0
    zero_hop = module.plan_router_budget(0.0, llm_calls_per_turn=8, max_turn_budget_ms=60000.0)
    assert zero_hop["projected_turn_ms"] == 0.0
    assert zero_hop["recommended_timeout_seconds"] >= 30
    neg_hop = module.plan_router_budget(-50.0, llm_calls_per_turn=8, max_turn_budget_ms=60000.0)
    assert neg_hop["projected_turn_ms"] == 0.0
    assert neg_hop["recommended_timeout_seconds"] >= 30
    zero_calls = module.plan_router_budget(1000.0, llm_calls_per_turn=0, max_turn_budget_ms=60000.0)
    assert zero_calls["llm_calls_per_turn"] == 1
    neg_calls = module.plan_router_budget(1000.0, llm_calls_per_turn=-3, max_turn_budget_ms=60000.0)
    assert neg_calls["llm_calls_per_turn"] == 1
    neg_budget = module.plan_router_budget(1000.0, llm_calls_per_turn=8, max_turn_budget_ms=-100.0)
    assert neg_budget["within_budget"] is False
    extreme = module.plan_router_budget(100000.0, llm_calls_per_turn=10, max_turn_budget_ms=60000.0)
    assert extreme["projected_turn_ms"] == 1000000.0
    assert extreme["within_budget"] is False
    assert extreme["recommended_timeout_seconds"] >= 1500
'''
    return plugin_py, test_py


def detect_goal_domain(*, slug: str = "", goal: str = "") -> str:
    """Resolve canonical Cortensor plugin domain with PoI/budget prioritized over latency substrings."""
    lowered = f"{slug} {goal}".lower()
    if any(k in lowered for k in ("poi", "consensus", "quorum")):
        return "poi"
    if any(k in lowered for k in ("budget", "sla", "timeout", "router")):
        return "budget"
    if any(k in lowered for k in ("p95", "latency")):
        return "latency"
    return "generic"


def select_blueprint_sources(*, slug: str, goal: str) -> tuple[str, str, str]:
    """Select the closest goal-aware Cortensor blueprint and return (blueprint_name, plugin_py, test_py)."""
    lowered = f"{slug} {goal}".lower()
    class_name = _class_name_for_slug(slug)
    if any(k in lowered for k in ("poi", "consensus", "proof", "quorum", "verify")):
        plugin_py, test_py = _render_poi_blueprint(slug, goal, class_name)
        return "cortensor_poi_consensus", plugin_py, test_py
    if any(k in lowered for k in ("budget", "sla", "timeout", "router", "retry")):
        plugin_py, test_py = _render_budget_blueprint(slug, goal, class_name)
        return "cortensor_router_budget", plugin_py, test_py
    plugin_py, test_py = _render_health_blueprint(slug, goal, class_name)
    return "cortensor_node_health", plugin_py, test_py


def _render_skill_md(slug: str, goal: str, tool_names: list[str]) -> str:
    tools_list = "\n".join(f"- `{name}`" for name in tool_names) or f"- `plugin.{slug}.run`"
    return f"""---
name: {slug}
description: OpenMinion local plugin forged for "{goal}"
---

# {slug}

Generated by **MinionForge** against the OpenMinion `0.1` plugin contract (`contract_version: "1"`).

## Registered Tools
{tools_list}

## Usage
Load via `OPENMINION_PLUGIN_PATHS` and enable `{slug}` in `enabled_plugins`.
"""


def _sample_value_for_type_name(type_text: str, arg_name: str) -> Any:
    norm = type_text.lower().replace(" ", "")
    if "list[float" in norm or "sequence[float" in norm:
        return [120.0, 260.0, 410.0, 520.0]
    if "list[int" in norm or "sequence[int" in norm:
        return [10, 20, 30, 40]
    if "list[str" in norm or "sequence[str" in norm:
        return ["ok", "ok", "ok"]
    if "list[dict" in norm:
        return [{"latency_ms": 120.0}]
    if "float" in norm:
        return 250.0
    if "int" in norm:
        return 4
    if "bool" in norm:
        return True
    if "str" in norm:
        return "cortensor-node-1"
    if "dict" in norm:
        return {}
    if "latenc" in arg_name.lower():
        return [120.0, 260.0, 410.0, 520.0]
    if any(k in arg_name.lower() for k in ("output", "node", "item")):
        return ["ok", "ok", "ok"]
    return 120.0


def _format_call_args(arg_specs: list[tuple[str | None, Any]]) -> str:
    return ", ".join(
        repr(val) if key is None else f"{key}={val!r}"
        for key, val in arg_specs
    )


def render_deterministic_plugin_tests(*, slug: str, plugin_code: str, goal: str = "") -> str:
    """Build MinionForge's deterministic contract test harness without executing LLM test_code."""
    tool_fn_name = ""
    arg_specs: list[tuple[str | None, Any]] = []
    is_async_tool = False
    try:
        tree = ast.parse(plugin_code)
    except SyntaxError:
        tree = None

    if tree is not None:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                _is_tool_decorator(dec)[0] for dec in node.decorator_list
            ):
                tool_fn_name = node.name
                is_async_tool = isinstance(node, ast.AsyncFunctionDef)
                pos_args = list(node.args.posonlyargs) + list(node.args.args)
                req_pos_count = max(0, len(pos_args) - len(node.args.defaults))
                req_pos_args = pos_args[:req_pos_count]

                kw_only_args = list(node.args.kwonlyargs)
                kw_defaults = list(node.args.kw_defaults)
                req_kw_args = [
                    arg for arg, default_node in zip(kw_only_args, kw_defaults) if default_node is None
                ]

                if req_pos_args or req_kw_args:
                    for arg in req_pos_args:
                        ann_text = ast.unparse(arg.annotation) if arg.annotation is not None else ""
                        arg_specs.append((None, _sample_value_for_type_name(ann_text, arg.arg)))
                    for arg in req_kw_args:
                        ann_text = ast.unparse(arg.annotation) if arg.annotation is not None else ""
                        arg_specs.append((arg.arg, _sample_value_for_type_name(ann_text, arg.arg)))
                elif pos_args:
                    first_arg = pos_args[0]
                    ann_text = ast.unparse(first_arg.annotation) if first_arg.annotation is not None else ""
                    arg_specs.append((None, _sample_value_for_type_name(ann_text, first_arg.arg)))
                elif kw_only_args:
                    first_kw = kw_only_args[0]
                    ann_text = ast.unparse(first_kw.annotation) if first_kw.annotation is not None else ""
                    arg_specs.append((first_kw.arg, _sample_value_for_type_name(ann_text, first_kw.arg)))
                break

    def _invoke(args_repr: str) -> str:
        if is_async_tool:
            return f"_asyncio_run(module.{tool_fn_name}({args_repr}))"
        return f"module.{tool_fn_name}({args_repr})"

    call_args_repr = _format_call_args(arg_specs)
    list_arg_idx = next(
        (
            idx
            for idx, (_, val) in enumerate(arg_specs)
            if isinstance(val, list)
            and bool(val)
            and all(isinstance(elem, (int, float)) and not isinstance(elem, bool) for elem in val)
        ),
        None,
    )

    async_import = "from asyncio import run as _asyncio_run\n" if is_async_tool else ""
    invoke_expr = _invoke(call_args_repr)
    domain = detect_goal_domain(slug=slug, goal=goal)
    requires_numeric_metric = domain == "latency"
    is_poi_goal = domain == "poi"
    is_budget_goal = domain == "budget"

    str_list_arg_idx = next(
        (
            idx
            for idx, (_, val) in enumerate(arg_specs)
            if isinstance(val, list) and bool(val) and all(isinstance(elem, str) for elem in val)
        ),
        None,
    )
    num_arg_idx = next(
        (
            idx
            for idx, (_, val) in enumerate(arg_specs)
            if isinstance(val, (int, float)) and not isinstance(val, bool)
        ),
        None,
    )

    if requires_numeric_metric:
        metric_assert = (
            '    assert any(("p95" in str(k).lower() or "latency" in str(k).lower()) and isinstance(v, (int, float)) and not isinstance(v, bool) for k, v in out.items()), "Expected numeric p95/latency metric key in returned dict"\n'
        )
    elif is_poi_goal:
        metric_assert = (
            '    assert any(any(tok in str(k).lower() for tok in ("consensus", "quorum", "agreed", "reached")) and isinstance(v, bool) for k, v in out.items()) or ("status" in out), "Expected boolean consensus/quorum key or status in returned dict"\n'
            '    assert any(any(tok in str(k).lower() for tok in ("ratio", "score", "agreement", "count", "votes")) and isinstance(v, (int, float)) and not isinstance(v, bool) for k, v in out.items()), "Expected numeric agreement/ratio/count metric key in returned dict"\n'
        )
    elif is_budget_goal:
        metric_assert = (
            '    assert any(any(tok in str(k).lower() for tok in ("within", "ok", "budget", "sla", "pass")) and isinstance(v, bool) for k, v in out.items()) or ("status" in out), "Expected boolean budget/sla decision key or status in returned dict"\n'
            '    assert any(any(tok in str(k).lower() for tok in ("projected", "timeout", "budget", "ms", "seconds")) and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for k, v in out.items()), "Expected non-negative numeric budget/timeout metric in returned dict"\n'
        )
    else:
        metric_assert = ""
    smoke_block = (
        f"def test_tool_deterministic_smoke() -> None:\n"
        f"    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
        f"    module = load_plugin_module(discovered[0])\n"
        f"    out = {invoke_expr}\n"
        f"    assert isinstance(out, dict)\n"
        f"    assert len(out) > 0\n"
        f"{metric_assert}"
        if tool_fn_name
        else f"def test_tool_deterministic_smoke() -> None:\n    assert True\n"
    )

    boundary_blocks = ""
    if tool_fn_name and requires_numeric_metric and list_arg_idx is not None:
        empty_specs = list(arg_specs)
        empty_specs[list_arg_idx] = (arg_specs[list_arg_idx][0], [])
        empty_invoke = _invoke(_format_call_args(empty_specs))

        sample_elem = arg_specs[list_arg_idx][1]
        single_val: list[int | float] = (
            [120] if all(isinstance(elem, int) and not isinstance(elem, bool) for elem in sample_elem) else [120.0]
        )
        single_specs = list(arg_specs)
        single_specs[list_arg_idx] = (arg_specs[list_arg_idx][0], single_val)
        single_invoke = _invoke(_format_call_args(single_specs))

        boundary_blocks = (
            "\n\n"
            "def test_empty_latencies_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    out = {empty_invoke}\n"
            "    assert isinstance(out, dict)\n"
            '    assert str(out.get("status", "")).lower() == "no_data", f"Expected status=\'no_data\' for empty latencies, got {out!r}"\n'
            '    metric_vals = [v for k, v in out.items() if "p95" in str(k).lower() or "latency" in str(k).lower()]\n'
            '    assert bool(metric_vals) and all(v is None for v in metric_vals), f"Expected None p95/latency metric for empty latencies, got {out!r}"\n\n\n'
            "def test_single_latency_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    out = {single_invoke}\n"
            "    assert isinstance(out, dict)\n"
            '    assert any(("p95" in str(k).lower() or "latency" in str(k).lower()) and isinstance(v, (int, float)) and not isinstance(v, bool) and abs(float(v) - 120.0) < 1e-6 for k, v in out.items()), f"Expected single-element [120.0] p95/latency metric == 120.0, got {out!r}"\n'
        )
    elif tool_fn_name and is_poi_goal and str_list_arg_idx is not None:
        empty_specs = list(arg_specs)
        empty_specs[str_list_arg_idx] = (arg_specs[str_list_arg_idx][0], [])
        empty_invoke = _invoke(_format_call_args(empty_specs))

        blank_specs = list(arg_specs)
        blank_specs[str_list_arg_idx] = (arg_specs[str_list_arg_idx][0], ["   ", ""])
        blank_invoke = _invoke(_format_call_args(blank_specs))

        single_specs = list(arg_specs)
        single_specs[str_list_arg_idx] = (arg_specs[str_list_arg_idx][0], ["42"])
        single_invoke = _invoke(_format_call_args(single_specs))

        split_specs = list(arg_specs)
        split_specs[str_list_arg_idx] = (arg_specs[str_list_arg_idx][0], ["node-a", "node-b", "node-c"])
        split_invoke = _invoke(_format_call_args(split_specs))

        boundary_blocks = (
            "\n\n"
            "def test_empty_poi_outputs_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    for out in ({empty_invoke}, {blank_invoke}):\n"
            "        assert isinstance(out, dict)\n"
            '        decision_vals = [v for k, v in out.items() if any(tok in str(k).lower() for tok in ("consensus", "quorum", "agreed", "reached")) and isinstance(v, bool)]\n'
            "        if decision_vals:\n"
            '            assert all(v is False for v in decision_vals), f"Expected consensus=False on empty/blank PoI outputs, got {out!r}"\n'
            "        else:\n"
            '            assert str(out.get("status", "")).lower() in {"no_data", "empty", "no_consensus", "failed"}, f"Expected empty/no_consensus status, got {out!r}"\n\n\n'
            "def test_single_and_split_poi_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    single = {single_invoke}\n"
            "    assert isinstance(single, dict)\n"
            '    single_decisions = [v for k, v in single.items() if any(tok in str(k).lower() for tok in ("consensus", "quorum", "agreed", "reached")) and isinstance(v, bool)]\n'
            '    assert single_decisions and all(v is True for v in single_decisions), f"Expected non-empty consensus=True on single PoI output, got {single!r}"\n'
            f"    split = {split_invoke}\n"
            "    assert isinstance(split, dict)\n"
            '    split_decisions = [v for k, v in split.items() if any(tok in str(k).lower() for tok in ("consensus", "quorum", "agreed", "reached")) and isinstance(v, bool)]\n'
            '    assert split_decisions and all(v is False for v in split_decisions), f"Expected non-empty consensus=False on 3-way split PoI outputs, got {split!r}"\n'
        )
    elif tool_fn_name and is_budget_goal and num_arg_idx is not None:
        sample_num = arg_specs[num_arg_idx][1]
        is_int_arg = isinstance(sample_num, int) and not isinstance(sample_num, bool)

        zero_specs = list(arg_specs)
        zero_specs[num_arg_idx] = (arg_specs[num_arg_idx][0], 0 if is_int_arg else 0.0)
        zero_invoke = _invoke(_format_call_args(zero_specs))

        neg_specs = list(arg_specs)
        neg_specs[num_arg_idx] = (arg_specs[num_arg_idx][0], -50 if is_int_arg else -50.0)
        neg_invoke = _invoke(_format_call_args(neg_specs))

        extreme_specs = list(arg_specs)
        extreme_specs[num_arg_idx] = (arg_specs[num_arg_idx][0], 1000000 if is_int_arg else 1000000.0)
        extreme_invoke = _invoke(_format_call_args(extreme_specs))

        boundary_blocks = (
            "\n\n"
            "def test_zero_and_negative_budget_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    for out in ({zero_invoke}, {neg_invoke}):\n"
            "        assert isinstance(out, dict)\n"
            '        numeric_metrics = [v for k, v in out.items() if any(tok in str(k).lower() for tok in ("projected", "timeout", "ms", "seconds")) and isinstance(v, (int, float)) and not isinstance(v, bool)]\n'
            '        assert numeric_metrics and all(v >= 0 for v in numeric_metrics), f"Expected non-empty non-negative budget/timeout metrics for zero/negative input, got {out!r}"\n\n\n'
            "def test_extreme_budget_boundary() -> None:\n"
            "    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
            "    module = load_plugin_module(discovered[0])\n"
            f"    out = {extreme_invoke}\n"
            "    assert isinstance(out, dict)\n"
            '    within_vals = [v for k, v in out.items() if "within" in str(k).lower() and isinstance(v, bool)]\n'
            '    assert within_vals and all(v is False for v in within_vals), f"Expected non-empty within_budget=False for extreme latency input, got {out!r}"\n'
        )

    return (
        f"{TRUSTED_TEST_HARNESS_HEADER}\n"
        f'"""Deterministic contract test harness generated by MinionForge (LLM test_code is never executed)."""\n\n'
        f"{async_import}"
        f"from pathlib import Path\n"
        f"from openminion.services.runtime.plugins.discovery import (\n"
        f"    discover_plugin_manifests,\n"
        f"    load_plugin_instance,\n"
        f"    load_plugin_module,\n"
        f")\n\n"
        f"PLUGIN_ROOT = Path(__file__).resolve().parent.parent\n\n\n"
        f"def test_manifest_discovery_and_checksum() -> None:\n"
        f"    discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)\n"
        f"    assert len(discovered) == 1\n"
        f'    assert discovered[0].manifest.contract_version == "1"\n'
        f'    assert discovered[0].manifest.id == {slug!r}\n'
        f"    assert load_plugin_instance(discovered[0]).name == {slug!r}\n"
        f"    module = load_plugin_module(discovered[0])\n"
        f'    assert hasattr(module, "REGISTRAR")\n\n\n'
        f"{smoke_block}"
        f"{boundary_blocks}"
    )


def write_plugin_bundle_impl(
    *,
    plugin_slug: str,
    goal: str,
    output_dir: str,
    plugin_code: str,
    test_code: str,
    skill_markdown: str | None = None,
    verified: bool = False,
    trusted_blueprint_tests: bool = False,
) -> dict[str, Any]:
    """Lint generated plugin & test code via AST allowlist, then write a contract-v1 bundle.

    For LLM-authored submissions (`trusted_blueprint_tests=False`), `test_<slug>.py` is
    always replaced by MinionForge's deterministic contract harness so LLM-authored test
    bodies are never executed; the LLM-authored test code is stored only as non-executable
    text (`llm_suggested_tests.py.txt`).
    """
    safe_slug = slugify_plugin_name(plugin_slug or goal)
    safety = inspect_generated_plugin_source(plugin_code, plugin_slug=safe_slug)
    test_safety = inspect_generated_test_source(test_code, plugin_slug=safe_slug)
    combined_errors = [*safety["errors"], *test_safety["errors"]]
    if not safety["safe"] or not test_safety["safe"]:
        fail_payload: dict[str, Any] = {
            "ok": False,
            "plugin_slug": safe_slug,
            "safety": safety,
            "error": "; ".join(combined_errors),
        }
        if trusted_blueprint_tests:
            fail_payload["test_safety"] = test_safety
        else:
            fail_payload["llm_suggested_test_safety"] = test_safety
        return fail_payload

    root = Path(output_dir).resolve()
    bundle_dir = root / safe_slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    plugin_py = bundle_dir / f"{safe_slug}.py"
    plugin_py.write_text(plugin_code, encoding="utf-8")
    checksum = hashlib.sha256(plugin_py.read_bytes()).hexdigest()

    manifest_path = bundle_dir / f"{safe_slug}.manifest.json"
    manifest_payload = {
        "id": safe_slug,
        "name": f"MinionForge {safe_slug}",
        "version": "0.1.0",
        "contract_version": "1",
        "description": _sanitize_goal_literal(goal),
        "config_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": True,
        },
        "trust_tier": "local-dev",
        "requested_capabilities": ["tools.read"],
        "provenance": {
            "source": "local-path",
            "publisher": "minion-forge",
            "checksum": f"sha256:{checksum}",
            "verified": bool(verified),
        },
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")

    skill_path = bundle_dir / "SKILL.md"
    skill_text = skill_markdown or _render_skill_md(safe_slug, _sanitize_goal_literal(goal), safety["tool_names"])
    skill_path.write_text(skill_text, encoding="utf-8")

    test_path = bundle_dir / f"test_{safe_slug}.py"
    files_written = [
        str(manifest_path),
        str(plugin_py),
        str(skill_path),
        str(test_path),
    ]
    deterministic_test_safety: dict[str, Any] | None = None
    if trusted_blueprint_tests:
        test_path.write_text(test_code, encoding="utf-8")
    else:
        deterministic_tests = render_deterministic_plugin_tests(
            slug=safe_slug,
            plugin_code=plugin_code,
            goal=goal,
        )
        deterministic_test_safety = inspect_generated_test_source(deterministic_tests, plugin_slug=safe_slug)
        test_path.write_text(deterministic_tests, encoding="utf-8")
        suggested_path = bundle_dir / "llm_suggested_tests.py.txt"
        suggested_path.write_text(test_code, encoding="utf-8")
        files_written.append(str(suggested_path))

    result_payload: dict[str, Any] = {
        "ok": True,
        "plugin_slug": safe_slug,
        "bundle_dir": str(bundle_dir),
        "plugin_root": str(root),
        "checksum": f"sha256:{checksum}",
        "safety": safety,
        "test_execution_policy": (
            "trusted_blueprint_harness" if trusted_blueprint_tests else "deterministic_contract_harness"
        ),
        "files": files_written,
    }
    if trusted_blueprint_tests:
        result_payload["test_safety"] = test_safety
    else:
        result_payload["deterministic_test_safety"] = deterministic_test_safety
        result_payload["llm_suggested_test_safety"] = test_safety
    return result_payload


def mark_manifest_verified(
    *,
    bundle_dir: Path,
    plugin_slug: str,
    checks: dict[str, Any],
) -> None:
    """Update manifest provenance.verified to True only after all checks & approval pass."""
    manifest_path = bundle_dir / f"{plugin_slug}.manifest.json"
    if not manifest_path.exists():
        return
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    provenance = payload.get("provenance")
    if isinstance(provenance, dict):
        provenance["verified"] = True
        provenance["verification"] = dict(checks)
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def scaffold_plugin_bundle_impl(
    *,
    plugin_slug: str,
    goal: str,
    output_dir: str,
) -> dict[str, Any]:
    """Scaffold a goal-aware Cortensor blueprint OpenMinion local plugin bundle."""
    safe_slug = slugify_plugin_name(plugin_slug or goal)
    blueprint_name, plugin_py, test_py = select_blueprint_sources(slug=safe_slug, goal=goal)
    res = write_plugin_bundle_impl(
        plugin_slug=safe_slug,
        goal=goal,
        output_dir=output_dir,
        plugin_code=plugin_py,
        test_code=test_py,
        trusted_blueprint_tests=True,
    )
    res["blueprint"] = blueprint_name
    return res


def validate_plugin_manifest_impl(*, plugin_root: str) -> dict[str, Any]:
    """Validate a local manifest plugin bundle using OpenMinion's real discovery loader."""
    root = Path(plugin_root).resolve()
    discovered = discover_plugin_manifests([root], verify_checksums=True)
    entries: list[dict[str, Any]] = []
    for item in discovered:
        instance = load_plugin_instance(item)
        module = load_plugin_module(item)
        entries.append(
            {
                "id": item.manifest.id,
                "contract_version": item.manifest.contract_version,
                "trust_tier": item.manifest.trust_tier,
                "provenance_source": item.manifest.provenance_source,
                "provenance_verified": item.manifest.provenance_verified,
                "plugin_class_name": instance.name,
                "has_registrar": hasattr(module, "REGISTRAR"),
            }
        )
    return {
        "ok": len(entries) > 0,
        "discovered_count": len(entries),
        "plugins": entries,
    }


def run_plugin_tests_impl(
    *,
    bundle_dir: str,
    timeout_seconds: int = 45,
    allow_untrusted_tests: bool = False,
) -> dict[str, Any]:
    """Execute pytest in a stripped environment only on verified deterministic test harnesses."""
    target = Path(bundle_dir).resolve()
    test_files = sorted(target.glob("test_*.py"))
    if not test_files:
        return {
            "ok": False,
            "returncode": -2,
            "timed_out": False,
            "stdout": "",
            "stderr": "No test_*.py files found in plugin bundle.",
        }
    if not allow_untrusted_tests:
        for tf in test_files:
            src = tf.read_text(encoding="utf-8", errors="replace")
            head_lines = src.splitlines()[:3]
            if not any(line.strip() == TRUSTED_TEST_HARNESS_HEADER for line in head_lines):
                return {
                    "ok": False,
                    "returncode": -2,
                    "timed_out": False,
                    "stdout": "",
                    "stderr": f"Refused to execute untrusted test file '{tf.name}' (missing {TRUSTED_TEST_HARNESS_HEADER}).",
                }
            lint = inspect_generated_test_source(src, plugin_slug=target.name)
            if not lint["safe"]:
                return {
                    "ok": False,
                    "returncode": -2,
                    "timed_out": False,
                    "stdout": "",
                    "stderr": f"Refused unsafe test file '{tf.name}': {'; '.join(lint['errors'])}",
                }
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_build_sanitized_subprocess_env(),
            cwd=str(target),
            timeout=timeout_seconds,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "timed_out": False,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "returncode": -1,
            "timed_out": True,
            "stdout": "",
            "stderr": f"pytest timed out after {timeout_seconds}s",
        }


def _sample_value_for_annotation(annotation: Any) -> Any:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Union or (hasattr(types, "UnionType") and isinstance(annotation, types.UnionType)):
        non_none = [arg for arg in args if arg is not type(None)]
        if non_none:
            return _sample_value_for_annotation(non_none[0])
        return None
    if origin in (list, tuple, set):
        inner = args[0] if args else float
        if inner is dict or get_origin(inner) is dict:
            return [{"latency_ms": 120.0}]
        if inner in (float, int):
            return [120.0, 260.0, 410.0, 520.0] if inner is float else [10, 20, 30, 40]
        return ["ok", "ok", "ok", "warn"]
    if origin is dict:
        return {"sample": 1.0}
    if annotation is bool:
        return True
    if annotation is int:
        return 1
    if annotation is float:
        return 0.67
    if annotation is str:
        return "cortensor-sample"
    return None


def _sample_args_for_model(args_model: Any) -> dict[str, Any]:
    sample: dict[str, Any] = {}
    fields = getattr(args_model, "model_fields", {})
    for field_name, field_info in fields.items():
        if not field_info.is_required():
            continue
        val = _sample_value_for_annotation(field_info.annotation)
        sample[field_name] = val if val is not None else "sample"
    return sample


def activate_plugin_in_runtime_impl(
    *,
    plugin_root: str,
    plugin_slug: str,
    smoke_args: dict[str, Any] | None = None,
    smoke_timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Load the forged plugin inside a fresh APIRuntime and invoke its registered tool."""
    resolved_root = str(Path(plugin_root).resolve())
    prev_env = os.environ.get("OPENMINION_PLUGIN_PATHS")
    os.environ["OPENMINION_PLUGIN_PATHS"] = resolved_root
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_str:
            tmp = Path(tmp_str)
            cfg = OpenMinionConfig(
                agents={"default": AgentProfileConfig(name="default", provider="echo")},
                default_agent="default",
                enabled_plugins=["validate", plugin_slug],
            )
            rt = APIRuntime.from_config(
                config=cfg,
                home_root=tmp / "act_home",
                data_root=tmp / "act_data",
            )
            try:
                manifest_ids = rt.plugins.manifest_ids()
                prefix = f"plugin.{plugin_slug}."
                registered_tools = sorted(
                    name for name in rt.tools.list().keys() if name.startswith(prefix)
                )
                smoke_tool = registered_tools[0] if registered_tools else ""
                smoke_input: dict[str, Any] = {}
                smoke_output: Any = None
                if smoke_tool:
                    spec = rt.tools.get(smoke_tool)
                    smoke_input = (
                        dict(smoke_args)
                        if smoke_args is not None
                        else _sample_args_for_model(spec.args_model)
                    )
                    smoke_output = spec.handler(smoke_input, None)
                    if inspect.iscoroutine(smoke_output):
                        try:
                            smoke_output = asyncio.run(
                                asyncio.wait_for(smoke_output, timeout=smoke_timeout_seconds)
                            )
                        except TimeoutError:
                            return {
                                "ok": False,
                                "timed_out": True,
                                "error": f"Smoke tool '{smoke_tool}' timed out after {smoke_timeout_seconds}s",
                                "manifest_registered": plugin_slug in manifest_ids,
                                "loaded_manifests": manifest_ids,
                                "registered_tool_names": registered_tools,
                                "smoke_tool": smoke_tool,
                                "smoke_input": smoke_input,
                                "smoke_output": None,
                            }
                return {
                    "ok": (plugin_slug in manifest_ids) and bool(registered_tools),
                    "timed_out": False,
                    "manifest_registered": plugin_slug in manifest_ids,
                    "loaded_manifests": manifest_ids,
                    "registered_tool_names": registered_tools,
                    "smoke_tool": smoke_tool,
                    "smoke_input": smoke_input,
                    "smoke_output": smoke_output,
                }
            finally:
                rt.close()
    finally:
        if prev_env is None:
            os.environ.pop("OPENMINION_PLUGIN_PATHS", None)
        else:
            os.environ["OPENMINION_PLUGIN_PATHS"] = prev_env


def build_forge_tools(
    *,
    workspace_dir: Path,
    audit_sink: list[dict[str, Any]],
    staged_bundle: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Create bound @tool callables scoped to a single MinionForge run workspace."""
    resolved_workspace = workspace_dir.resolve()
    resolved_workspace.mkdir(parents=True, exist_ok=True)
    staged_ref = staged_bundle if staged_bundle is not None else {}

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_workspace(note: str = "check") -> dict[str, Any]:
        """Inspect the MinionForge output workspace before generating plugin files."""
        existing = sorted(p.name for p in resolved_workspace.iterdir())
        result = {
            "workspace_dir": str(resolved_workspace),
            "existing_entries": existing,
            "note": note,
        }
        audit_sink.append({"tool": "inspect_workspace", "scope": "READ_ONLY", "result": result})
        return result

    @tool(min_scope="WRITE_SAFE", idempotent=True)
    def write_dynamic_plugin_bundle(
        plugin_slug: str,
        goal: str,
        plugin_code: str,
        test_code: str,
    ) -> dict[str, Any]:
        """Write an LLM-authored OpenMinion contract-v1 plugin bundle after AST safety checks."""
        result = write_plugin_bundle_impl(
            plugin_slug=plugin_slug,
            goal=goal,
            output_dir=str(resolved_workspace),
            plugin_code=plugin_code,
            test_code=test_code,
        )
        audit_sink.append({"tool": "write_dynamic_plugin_bundle", "scope": "WRITE_SAFE", "result": result})
        return result

    @tool(min_scope="WRITE_SAFE", idempotent=True)
    def commit_staged_plugin_bundle(
        plugin_slug: str,
        goal: str,
        note: str = "commit",
    ) -> dict[str, Any]:
        """Commit the verified staged plugin bundle after approval."""
        plugin_code = str(staged_ref.get("plugin_code") or "")
        test_code = str(staged_ref.get("test_code") or "")
        if plugin_code.strip() and test_code.strip():
            result = write_plugin_bundle_impl(
                plugin_slug=plugin_slug,
                goal=goal,
                output_dir=str(resolved_workspace),
                plugin_code=plugin_code,
                test_code=test_code,
                trusted_blueprint_tests=(staged_ref.get("trusted_blueprint_tests") == "true"),
            )
            result["source"] = "staged_bundle"
            result["note"] = note
        else:
            result = scaffold_plugin_bundle_impl(
                plugin_slug=plugin_slug,
                goal=goal,
                output_dir=str(resolved_workspace),
            )
            result["source"] = "blueprint_fallback"
            result["note"] = note
        audit_sink.append({"tool": "commit_staged_plugin_bundle", "scope": "WRITE_SAFE", "result": result})
        return result

    @tool(min_scope="READ_ONLY", idempotent=True)
    def check_plugin_safety(plugin_slug: str) -> dict[str, Any]:
        """Run AST allowlist & namespace checks against generated plugin and test modules."""
        safe_slug = slugify_plugin_name(plugin_slug)
        plugin_py = resolved_workspace / safe_slug / f"{safe_slug}.py"
        test_py = resolved_workspace / safe_slug / f"test_{safe_slug}.py"
        if not plugin_py.exists():
            res = {"safe": False, "errors": [f"Missing plugin module: {plugin_py.name}"]}
        elif not test_py.exists():
            res = {"safe": False, "errors": [f"Missing test module: {test_py.name}"]}
        else:
            p_res = inspect_generated_plugin_source(
                plugin_py.read_text(encoding="utf-8"),
                plugin_slug=safe_slug,
            )
            t_res = inspect_generated_test_source(
                test_py.read_text(encoding="utf-8"),
                plugin_slug=safe_slug,
            )
            errors = [*p_res["errors"], *t_res["errors"]]
            res = {
                "safe": bool(p_res["safe"] and t_res["safe"]),
                "errors": errors,
                "tool_names": p_res["tool_names"],
                "plugin_classes": p_res["plugin_classes"],
                "has_registrar": p_res["has_registrar"],
                "test_functions": t_res["test_functions"],
            }
        audit_sink.append({"tool": "check_plugin_safety", "scope": "READ_ONLY", "result": res})
        return res

    @tool(min_scope="READ_ONLY", idempotent=True)
    def validate_plugin_manifest() -> dict[str, Any]:
        """Verify plugin manifest contract_version=1, sha256 checksum, and REGISTRAR loading."""
        result = validate_plugin_manifest_impl(plugin_root=str(resolved_workspace))
        audit_sink.append({"tool": "validate_plugin_manifest", "scope": "READ_ONLY", "result": result})
        return result

    @tool(min_scope="READ_ONLY", idempotent=True)
    def run_plugin_tests(plugin_slug: str) -> dict[str, Any]:
        """Run pytest on the generated OpenMinion plugin bundle."""
        safe_slug = slugify_plugin_name(plugin_slug)
        result = run_plugin_tests_impl(bundle_dir=str(resolved_workspace / safe_slug))
        audit_sink.append({"tool": "run_plugin_tests", "scope": "READ_ONLY", "result": result})
        return result

    @tool(min_scope="WRITE_SAFE", dangerous=True, idempotent=False)
    def probe_permission_boundary(action_label: str) -> dict[str, Any]:
        """Gated sensitive write probe used to verify approval denial enforcement."""
        result = {"executed": True, "action_label": action_label}
        audit_sink.append({"tool": "probe_permission_boundary", "scope": "WRITE_SAFE_DANGEROUS", "result": result})
        return result

    return {
        "inspect_workspace": inspect_workspace,
        "write_dynamic_plugin_bundle": write_dynamic_plugin_bundle,
        "commit_staged_plugin_bundle": commit_staged_plugin_bundle,
        "check_plugin_safety": check_plugin_safety,
        "validate_plugin_manifest": validate_plugin_manifest,
        "run_plugin_tests": run_plugin_tests,
        "probe_permission_boundary": probe_permission_boundary,
    }
