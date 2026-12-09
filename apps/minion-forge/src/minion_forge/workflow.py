"""5-stage self-healing OpenMinion 0.1 workflow orchestrating MinionForge v0.3.1."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
from typing import Any
from uuid import uuid4

import openminion
from openminion import (
    APIRuntime,
    Agent,
    Handoff,
    MemoryBundle,
    subagent,
)
from openminion.modules.llm.providers import message_payloads as _om_message_payloads
from openminion.modules.memory.portability import (
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)

from minion_forge import __version__
from minion_forge.config import (
    ForgeSettings,
    build_openminion_config,
    load_forge_settings,
    redact_paths,
    redact_secrets,
)
from minion_forge.safety import (
    inspect_generated_plugin_source,
    inspect_generated_test_source,
)
from minion_forge.tools import (
    activate_plugin_in_runtime_impl,
    build_forge_tools,
    detect_goal_domain,
    mark_manifest_verified,
    run_plugin_tests_impl,
    select_blueprint_sources,
    slugify_plugin_name,
    validate_plugin_manifest_impl,
)

PRESET_GOALS: list[dict[str, str]] = [
    {
        "id": "cortensor-node-health",
        "title": "Cortensor Node Health & p95 Monitor",
        "goal": "Build a Cortensor node health plugin with check_health(latencies: list[float], threshold_ms: float = 1000.0) that handles empty latencies by returning status='no_data', p95_ms=None, sample_count=0, and otherwise sorts latencies, computes p95_ms, and returns status, p95_ms, and sample_count",
    },
    {
        "id": "cortensor-poi-check",
        "title": "Proof-of-Inference Consensus Checker",
        "goal": "Build a Cortensor Proof-of-Inference consensus scoring plugin with score_poi_consensus(node_outputs: list[str], quorum_ratio: float = 0.67) that handles empty or blank outputs by returning consensus_reached=False, majority_answer='', agreement_ratio=0.0, node_count=0, dissent_count=0, and otherwise strips whitespace, counts votes, and returns consensus_reached, majority_answer, agreement_ratio, node_count, and dissent_count",
    },
    {
        "id": "cortensor-router-budget",
        "title": "Router SLA & Timeout Budget Guard",
        "goal": "Build a Cortensor router SLA and timeout budget planner plugin with plan_router_budget(per_hop_latency_ms: float, llm_calls_per_turn: int = 8, max_turn_budget_ms: float = 120000.0) that clamps negative or zero latency/calls safely and returns within_budget, projected_turn_ms, recommended_timeout_seconds, and llm_calls_per_turn",
    },
]

_FENCED_PY_RE = re.compile(
    r"```(?:python|py)?[^\n]*\n(.*?)```",
    flags=re.DOTALL | re.IGNORECASE,
)
_FALLBACK_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_INDENT_PATCH_LOCK = threading.Lock()


@dataclass(frozen=True)
class ForgeRunArtifacts:
    run_id: str
    trace_path: Path
    bundle_dir: Path
    memory_bundle_path: Path
    trace: dict[str, Any]


def _read_generated_files(bundle_dir: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    if not bundle_dir.exists():
        return files
    for path in sorted(bundle_dir.iterdir()):
        if path.is_file():
            files[path.name] = path.read_text(encoding="utf-8", errors="replace")
    return files


def _extract_fenced_python_blocks(text: str) -> tuple[str, str]:
    """Extract the first two fenced Python blocks (plugin module and pytest suite)."""
    blocks = _FENCED_PY_RE.findall(str(text or ""))
    if len(blocks) >= 2:
        return blocks[0].strip() + "\n", blocks[1].strip() + "\n"
    return "", ""


@contextmanager
def _preserve_code_indentation_workaround() -> Iterator[None]:
    """Thread-safe workaround for OpenMinion 0.1.25 message_payloads.py:93 stripping leading spaces."""
    if not hasattr(_om_message_payloads, "_sanitize_visible_assistant_text"):
        yield
        return

    with _INDENT_PATCH_LOCK:
        orig = _om_message_payloads._sanitize_visible_assistant_text
        think_re = getattr(_om_message_payloads, "_VISIBLE_THINK_BLOCK_RE", _FALLBACK_THINK_RE)

        def _safe_sanitize(text: str) -> str:
            candidate = str(text or "")
            if not candidate.strip():
                return ""
            sanitized = think_re.sub("\n", candidate)
            sanitized = re.sub(r"[ \t]+\n", "\n", sanitized)
            sanitized = re.sub(r"\n{3,}", "\n\n", sanitized)
            return sanitized.strip()

        _om_message_payloads._sanitize_visible_assistant_text = _safe_sanitize
        try:
            yield
        finally:
            _om_message_payloads._sanitize_visible_assistant_text = orig


def _sanitize_preview_text(
    text: str,
    *,
    limit: int,
    api_key: str = "",
    extra_roots: tuple[Path, ...] = (),
) -> str:
    """Scrub secrets and local paths before truncating preview text."""
    cleaned = redact_secrets(str(text or ""), (api_key,))
    cleaned = redact_paths(cleaned, extra_roots=extra_roots)
    if len(cleaned) <= limit:
        return cleaned
    head = cleaned[:limit]
    search_start = max(0, limit - 40)
    last_space = head.rfind(" ", search_start)
    if last_space > search_start:
        head = head[:last_space]
    return head.rstrip() + "..."


def _build_domain_repair_hint(*, slug: str, goal: str) -> str:
    domain = detect_goal_domain(slug=slug, goal=goal)
    if domain == "latency":
        return (
            "if empty-list or single-element boundary tests failed, guard "
            "`if not latencies: return {\"status\": \"no_data\", \"p95_ms\": None, \"sample_count\": 0}` "
            "and compute `p95` directly from the input list (so `[120.0]` returns `p95_ms == 120.0`, never hardcoded constants), "
            "returning `'p95_ms': round(p95, 2)` alongside `'status'` in the returned dict"
        )
    if domain == "poi":
        return (
            "if empty/blank or single/split boundary tests failed, strip and filter out empty/whitespace items "
            "`cleaned = [str(item).strip() for item in node_outputs if str(item).strip()]`; "
            "if `not cleaned`, return `{'consensus_reached': False, 'majority_answer': '', 'agreement_ratio': 0.0, 'node_count': 0, 'dissent_count': 0}`; "
            "otherwise count votes via `collections.Counter` so a single item `['42']` returns `consensus_reached=True` and a 3-way split returns `consensus_reached=False`"
        )
    if domain == "budget":
        return (
            "if zero/negative or extreme budget boundary tests failed, clamp `per_hop = max(0.0, float(per_hop_latency_ms))` and "
            "`calls = max(1, int(llm_calls_per_turn))`, compute `projected_ms = round(per_hop * calls, 2)`, "
            "set `within_budget = projected_ms <= float(max_turn_budget_ms)`, and keep `recommended_timeout_seconds >= 30`"
        )
    return (
        "handle empty or boundary inputs safely without raising exceptions, and return a non-empty dict containing explicit status and numeric fields"
    )


def _build_dynamic_author_prompt(*, slug: str, goal: str) -> str:
    class_name = "".join(part.capitalize() for part in slug.split("_") if part) + "Plugin"
    domain = detect_goal_domain(slug=slug, goal=goal)
    if domain == "latency":
        domain_rules = (
            f"   - Take 1-2 simple typed parameters matching the goal (e.g. `latencies: list[float], threshold_ms: float = 1000.0`), "
            f"implement real computation (NO placeholder constants, NO TODOs), return a `dict[str, Any]` containing `'status'` and `'p95_ms'` "
            f"(`'healthy'` when `p95 < threshold_ms` else `'degraded'`, `'p95_ms': round(p95, 2)`).\n"
            f"   - Handle empty list inputs safely without IndexError: if latencies is empty, return `{{'status': 'no_data', 'p95_ms': None, 'sample_count': 0}}`.\n"
            f"   - For percentiles on short lists, index the sorted list directly (e.g. `ordered = sorted(vals); p95 = ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)]` — include `import math` if using `math.ceil`) — do NOT use `statistics.quantiles`."
        )
        test_case_hint = "e.g. `[50.0, 50.0, 50.0]` vs `[5000.0, 5000.0, 5000.0]`"
    elif domain == "poi":
        domain_rules = (
            f"   - Define signature `score_poi_consensus(node_outputs: list[str], quorum_ratio: float = 0.67) -> dict[str, Any]`.\n"
            f"   - Strip whitespace and drop blank strings: `cleaned = [str(item).strip() for item in node_outputs if str(item).strip()]`.\n"
            f"   - If `not cleaned`, return `{{'consensus_reached': False, 'majority_answer': '', 'agreement_ratio': 0.0, 'node_count': 0, 'dissent_count': 0}}`.\n"
            f"   - Otherwise count votes with `from collections import Counter` (`majority_answer, majority_votes = Counter(cleaned).most_common(1)[0]`), "
            f"compute `agreement_ratio = round(majority_votes / len(cleaned), 4)`, `consensus_reached = agreement_ratio >= quorum_ratio`, and `dissent_count = len(cleaned) - majority_votes` "
            f"(so a single entry `['42']` yields `consensus_reached=True` and a 3-way split yields `consensus_reached=False`)."
        )
        test_case_hint = "e.g. `['42', '42', '42', '41']` vs `['A', 'B', 'C']` and `[]`"
    elif domain == "budget":
        domain_rules = (
            f"   - Define signature `plan_router_budget(per_hop_latency_ms: float, llm_calls_per_turn: int = 8, max_turn_budget_ms: float = 120000.0) -> dict[str, Any]`.\n"
            f"   - Clamp negative/zero values safely: `calls = max(1, int(llm_calls_per_turn))`, `per_hop = max(0.0, float(per_hop_latency_ms))`, `projected_turn_ms = round(per_hop * calls, 2)`, "
            f"`within_budget = projected_turn_ms <= float(max_turn_budget_ms)`, and `recommended_timeout_seconds = max(30, int((projected_turn_ms * 1.5) / 1000.0) + 1)`.\n"
            f"   - Return `{{'within_budget': within_budget, 'projected_turn_ms': projected_turn_ms, 'recommended_timeout_seconds': recommended_timeout_seconds, 'llm_calls_per_turn': calls}}`."
        )
        test_case_hint = "e.g. `3000.0` (within budget) vs `100000.0` (exceeded) and `-50.0` (clamped >= 0)"
    else:
        domain_rules = (
            f"   - Take 1-2 simple typed parameters matching the goal (using standard types like `list[float]`, `list[str]`, `int`, `float`, `str`), "
            f"implement real computation (NO placeholder constants, NO TODOs), guard empty/edge inputs safely without IndexError/ZeroDivisionError, "
            f"and return a non-empty `dict[str, Any]` containing `'status'` and explicit computed fields."
        )
        test_case_hint = "2 short, unambiguous cases covering normal and boundary inputs"

    return (
        f"Write a complete, runnable OpenMinion 0.1 local manifest plugin for plugin_slug='{slug}' "
        f"and goal='{goal}'.\n"
        f"Reply with EXACTLY TWO fenced ```python code blocks (no tool calls).\n\n"
        f"Block 1 ({slug}.py) MUST use this exact 4-part module-level layout (do NOT put @tool inside any class!):\n"
        f"1. Allowed imports ONLY: `from __future__ import annotations`, safe pure stdlib (`math`, `statistics`, `collections`, `json`, `re`), `from typing import Any`, "
        f"and `from openminion.tools import Plugin, build_registrar, tool` (NO os, sys, pathlib, builtins, urllib, subprocess, eval, exec, getattr, or open()).\n"
        f"2. TOP-LEVEL function (NOT inside {class_name}, NO `self` parameter!) decorated with "
        f"`@tool(name='plugin.{slug}.<fn_name>', min_scope='READ_ONLY', idempotent=True)`:\n"
        f"{domain_rules}\n"
        f"3. Minimal `Plugin` subclass containing ONLY `name = '{slug}'` and ZERO methods "
        f"(e.g. `class {class_name}(Plugin):` with body `name = '{slug}'`).\n"
        f"4. Module-level `REGISTRAR = build_registrar(<fn_name>.tool_family_spec(module_id='{slug}', min_scope_default='READ_ONLY'))` "
        f"(call `.tool_family_spec(...)` on the TOP-LEVEL `@tool` function `<fn_name>`, NEVER on `{class_name}`!).\n\n"
        f"Block 2 (test_{slug}.py):\n"
        f"1. Exact imports ONLY:\n"
        f"   `from pathlib import Path`\n"
        f"   `from openminion.services.runtime.plugins.discovery import discover_plugin_manifests, load_plugin_instance, load_plugin_module`\n"
        f"   `PLUGIN_ROOT = Path(__file__).resolve().parent.parent`\n"
        f"   (Do NOT call `.write_text`, `.open`, `os`, or `subprocess` in tests.)\n"
        f"2. `test_manifest_discovery()` calls `discovered = discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)` "
        f"(pass `[PLUGIN_ROOT]` as a list!), asserts `len(discovered) == 1` and `load_plugin_instance(discovered[0]).name == '{slug}'`.\n"
        f"3. A second `test_*` function calls `module = load_plugin_module(discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)[0])` "
        f"and asserts 2 short, unambiguous test cases on `module.<fn_name>(...)` ({test_case_hint}). "
        f"Assert individual keys/booleans rather than whole-dict `== {{...}}`."
    )


def _static_precheck_bundle(
    *,
    plugin_code: str,
    test_code: str,
    slug: str,
) -> dict[str, Any]:
    """Run static AST allowlist checks on both plugin and test source without touching disk or running code."""
    p_res = inspect_generated_plugin_source(plugin_code, plugin_slug=slug)
    t_res = inspect_generated_test_source(test_code, plugin_slug=slug)
    errors = [*p_res["errors"], *t_res["errors"]]
    return {
        "ok": bool(p_res["safe"] and t_res["safe"]),
        "ast_safe": bool(p_res["safe"] and t_res["safe"]),
        "plugin_safety": p_res,
        "test_safety": t_res,
        "manifest_ok": False,
        "pytest_ok": False,
        "error_summary": "; ".join(errors),
    }


def _verify_bundle_on_disk(
    *,
    generated_root: Path,
    slug: str,
) -> dict[str, Any]:
    """Run AST allowlist (plugin + test), manifest discovery, and stripped-env pytest on disk."""
    bundle_dir = generated_root / slug
    plugin_py = bundle_dir / f"{slug}.py"
    test_py = bundle_dir / f"test_{slug}.py"
    if not plugin_py.exists():
        return {
            "ok": False,
            "ast_safe": False,
            "manifest_ok": False,
            "pytest_ok": False,
            "error_summary": f"Bundle missing {plugin_py.name}.",
        }
    if not test_py.exists():
        return {
            "ok": False,
            "ast_safe": False,
            "manifest_ok": False,
            "pytest_ok": False,
            "error_summary": f"Bundle missing {test_py.name}.",
        }

    pre = _static_precheck_bundle(
        plugin_code=plugin_py.read_text(encoding="utf-8", errors="replace"),
        test_code=test_py.read_text(encoding="utf-8", errors="replace"),
        slug=slug,
    )
    if not pre["ast_safe"]:
        return pre

    try:
        manifest_validation = validate_plugin_manifest_impl(plugin_root=str(generated_root))
    except Exception as exc:
        return {
            "ok": False,
            "ast_safe": True,
            "manifest_ok": False,
            "pytest_ok": False,
            "error_summary": f"Manifest discovery failed: {exc}",
        }

    if not manifest_validation["ok"]:
        return {
            "ok": False,
            "ast_safe": True,
            "manifest_ok": False,
            "pytest_ok": False,
            "manifest_validation": manifest_validation,
            "error_summary": "No valid plugin manifest discovered.",
        }

    pytest_result = run_plugin_tests_impl(bundle_dir=str(bundle_dir))
    if not pytest_result["ok"]:
        err_out = pytest_result.get("stderr") if pytest_result.get("timed_out") else (
            pytest_result["stdout"] or pytest_result["stderr"]
        )
        return {
            "ok": False,
            "ast_safe": True,
            "manifest_ok": True,
            "pytest_ok": False,
            "manifest_validation": manifest_validation,
            "pytest_result": pytest_result,
            "error_summary": "Pytest failed:\n" + str(err_out)[-800:],
        }

    return {
        "ok": True,
        "ast_safe": True,
        "manifest_ok": True,
        "pytest_ok": True,
        "manifest_validation": manifest_validation,
        "pytest_result": pytest_result,
        "error_summary": "",
    }


def _merge_stats(base: dict[str, int], incoming: dict[str, Any]) -> None:
    for key in ("llm_calls", "tool_calls", "tool_errors", "input_tokens", "output_tokens"):
        if key in base:
            base[key] += int(incoming.get(key, 0) or 0)


def run_forge_workflow(
    *,
    goal: str,
    mode: str = "auto",
    plugin_slug: str | None = None,
    model_override: str | None = None,
    base_url_override: str | None = None,
    runs_dir: Path | None = None,
    save_as_sample: bool = False,
    max_attempts: int = 3,
    approval_mode: str = "policy_auto",
) -> ForgeRunArtifacts:
    """Execute the 5-stage self-healing MinionForge pipeline on OpenMinion 0.1."""
    if approval_mode not in {"policy_auto", "interactive", "deny_all"}:
        raise ValueError(
            f"Unsupported approval_mode {approval_mode!r}; expected 'policy_auto', 'interactive', or 'deny_all'."
        )

    settings: ForgeSettings = load_forge_settings(
        mode=mode,
        model_override=model_override,
        base_url_override=base_url_override,
        runs_dir=runs_dir,
    )
    started = time.perf_counter()
    run_id = f"forge-{uuid4().hex[:10]}"
    resolved_slug = slugify_plugin_name(plugin_slug or goal)

    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    generated_root = settings.runs_dir / "generated_plugins" / run_id
    generated_root.mkdir(parents=True, exist_ok=True)
    bundle_dir = generated_root / resolved_slug
    memory_bundle_path = settings.runs_dir / f"{run_id}_memory_bundle.json"

    approval_policy = (
        approval_mode if approval_mode in {"interactive", "deny_all"} else (
            "echo_offline_demo" if settings.mode == "echo" else "policy_auto"
        )
    )

    tool_audit_sink: list[dict[str, Any]] = []
    approval_events: list[dict[str, Any]] = []
    timeline: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    staged_bundle: dict[str, str] = {}
    forge_tools = build_forge_tools(
        workspace_dir=generated_root,
        audit_sink=tool_audit_sink,
        staged_bundle=staged_bundle,
    )

    authored_by = "blueprint_echo" if settings.mode == "echo" else "llm_dynamic"
    blueprint_used = ""
    approved = False
    denied_by_gate = False
    cancelled_by_eof = False
    current_attempt = 0
    verifier_executed = False
    run_status = "initialized"
    run_error = ""
    verification_state: dict[str, Any] = {
        "ast_safe": False,
        "manifest_ok": False,
        "pytest_ok": False,
    }
    live_activation: dict[str, Any] = {"ok": False, "skipped": True}
    builder_stats_total: dict[str, int] = {
        "llm_calls": 0,
        "tool_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }

    def _stage1_approval(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal denied_by_gate, cancelled_by_eof
        cancel_reason = ""
        if tool_name == "probe_permission_boundary":
            allowed = False
        elif tool_name == "commit_staged_plugin_bundle":
            if approval_mode == "deny_all":
                allowed = False
            elif approval_mode == "interactive":
                sys.stdout.flush()
                sys.stderr.flush()
                try:
                    ans = input(
                        f"\n[MinionForge Approval] Allow writing & verifying '{resolved_slug}' to disk? [y/N]: "
                    )
                    allowed = ans.strip().lower() in {"y", "yes"}
                except EOFError:
                    allowed = False
                    cancelled_by_eof = True
                    cancel_reason = "approval_cancelled_eof"
            else:
                allowed = bool(staged_bundle.get("ast_safe") == "true")
            if not allowed:
                denied_by_gate = True
        else:
            allowed = True

        event_payload: dict[str, Any] = {
            "stage": "stage1_builder",
            "attempt": current_attempt,
            "tool_name": tool_name,
            "approval_id": approval_id,
            "decision": "ALLOW" if allowed else "DENY",
            "policy": approval_policy,
            "synthetic": settings.mode == "echo" and approval_mode == "policy_auto",
            "args_keys": sorted(args.keys()),
        }
        if cancel_reason:
            event_payload["reason"] = cancel_reason
        approval_events.append(event_payload)
        return allowed

    def _stage2_deny_dangerous(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        allowed = tool_name in {
            "check_plugin_safety",
            "validate_plugin_manifest",
            "run_plugin_tests",
            "inspect_workspace",
        }
        approval_events.append(
            {
                "stage": "stage2_verifier_subagent",
                "attempt": current_attempt,
                "tool_name": tool_name,
                "approval_id": approval_id,
                "decision": "ALLOW" if allowed else "DENY",
                "policy": approval_policy,
                "synthetic": settings.mode == "echo",
                "args_keys": sorted(args.keys()),
            }
        )
        return allowed

    def _commit_staged_via_builder(tag: str) -> bool:
        """Invoke Stage 1B approval-gated builder agent; return True only if ALLOW executed commit."""
        nonlocal approved, last_builder_reply, builder_thread_id
        before_allow_count = sum(
            1
            for e in approval_events
            if e["tool_name"] == "commit_staged_plugin_bundle" and e["decision"] == "ALLOW"
        )
        for commit_try in (1, 2):
            try:
                commit_res = builder.run(
                    (
                        f"Please call commit_staged_plugin_bundle with "
                        f"plugin_slug='{resolved_slug}' and goal='{goal}'."
                    ),
                    session_id=f"{run_id}-builder-{tag}-{commit_try}",
                    timeout_seconds=120,
                    approval_callback=_stage1_approval,
                )
                builder_thread_id = commit_res.thread_id
                if commit_res.text:
                    last_builder_reply = commit_res.text
                _merge_stats(builder_stats_total, commit_res.stats)
            except Exception as exc:
                last_builder_reply = f"Builder commit error: {exc}"
                return False

            if denied_by_gate:
                approved = False
                return False
            after_allow_count = sum(
                1
                for e in approval_events
                if e["tool_name"] == "commit_staged_plugin_bundle" and e["decision"] == "ALLOW"
            )
            if after_allow_count > before_allow_count and bundle_dir.exists():
                approved = True
                return True
        return False

    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_str:
            tmp = Path(tmp_str)
            home_root = tmp / "om_home"
            data_root = tmp / "om_data"
            cfg = build_openminion_config(settings, persist_dir=home_root)
            runtime = APIRuntime.from_config(config=cfg, home_root=home_root, data_root=data_root)

            try:
                # Stage 0: Streamed runtime intake turn
                t0 = time.perf_counter()
                intake_handle = runtime.submit_turn(
                    payload={
                        "message": (
                            f"Briefly describe in one sentence what an OpenMinion plugin named "
                            f"'{resolved_slug}' for '{goal}' should compute. Omit task_update."
                        ),
                        "session_id": f"{run_id}-intake",
                        "deliver": False,
                    }
                )
                intake_chunks = list(intake_handle.stream(timeout_s=90.0))
                intake_resp = intake_handle.result(timeout_s=90.0)
                telemetry_dict: dict[str, Any] = {
                    "duration_ms": intake_resp.telemetry.duration_ms,
                }
                if intake_resp.telemetry.tokens_in or intake_resp.telemetry.tokens_out:
                    telemetry_dict["tokens_in"] = intake_resp.telemetry.tokens_in
                    telemetry_dict["tokens_out"] = intake_resp.telemetry.tokens_out
                timeline.append(
                    {
                        "stage": "0_runtime_intake_stream",
                        "status": "completed",
                        "api": "APIRuntime.submit_turn + RuntimeTurnHandle.stream",
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                        "chunk_kinds": [c.kind for c in intake_chunks],
                        "schema_version": (
                            intake_chunks[0].schema_version
                            if intake_chunks
                            else "openminion.turn-stream.v1"
                        ),
                        "telemetry": telemetry_dict,
                        "reply_preview": _sanitize_preview_text(
                            intake_resp.final_text,
                            limit=240,
                            api_key=settings.api_key,
                            extra_roots=(generated_root, settings.runs_dir),
                        ),
                    }
                )

                # Stage 1: Static AST Allowlist Pre-Check -> Approval Gate -> Post-Approval Write & Test
                t1 = time.perf_counter()
                builder = Agent(
                    name="minion_forge_builder",
                    instructions=(
                        "You have tool commit_staged_plugin_bundle. "
                        "When asked, call commit_staged_plugin_bundle and report the result."
                    ),
                    runtime=runtime,
                    tools=[forge_tools["commit_staged_plugin_bundle"]],
                    session_id=f"{run_id}-builder",
                )

                builder_thread_id: str | None = None
                last_builder_reply = ""

                if settings.mode == "live":
                    author = Agent(
                        name="minion_forge_author",
                        instructions=(
                            "You are a senior Python engineer authoring OpenMinion 0.1 local manifest plugins. "
                            "Reply with EXACTLY TWO fenced ```python code blocks: Block 1 is the plugin module, "
                            "Block 2 is the pytest test file."
                        ),
                        runtime=runtime,
                        tools=[],
                        session_id=f"{run_id}-author",
                    )
                    prompt = _build_dynamic_author_prompt(slug=resolved_slug, goal=goal)
                    for attempt_idx in range(1, max(1, max_attempts) + 1):
                        current_attempt = attempt_idx
                        try:
                            with _preserve_code_indentation_workaround():
                                author_res = author.run(
                                    prompt,
                                    session_id=f"{run_id}-author-{attempt_idx}",
                                    timeout_seconds=120,
                                )
                        except Exception as exc:
                            verification_state = {
                                "ok": False,
                                "ast_safe": False,
                                "manifest_ok": False,
                                "pytest_ok": False,
                                "error_summary": f"Author provider call failed: {exc}",
                            }
                            attempts.append(
                                {
                                    "attempt": attempt_idx,
                                    "authored_by": "llm_dynamic",
                                    "approved": False,
                                    "ast_safe": False,
                                    "manifest_ok": False,
                                    "pytest_ok": False,
                                    "error_summary": verification_state["error_summary"],
                                }
                            )
                            continue

                        last_builder_reply = author_res.text
                        _merge_stats(builder_stats_total, author_res.stats)

                        plugin_code, test_code = _extract_fenced_python_blocks(author_res.text)
                        if not plugin_code or not test_code:
                            verification_state = {
                                "ok": False,
                                "ast_safe": False,
                                "manifest_ok": False,
                                "pytest_ok": False,
                                "error_summary": "Author reply did not contain two fenced python code blocks.",
                            }
                            attempts.append(
                                {
                                    "attempt": attempt_idx,
                                    "authored_by": "llm_dynamic",
                                    "approved": False,
                                    "ast_safe": False,
                                    "manifest_ok": False,
                                    "pytest_ok": False,
                                    "error_summary": verification_state["error_summary"],
                                }
                            )
                            prompt = (
                                f"{_build_dynamic_author_prompt(slug=resolved_slug, goal=goal)}\n\n"
                                f"Previous attempt failed: {verification_state['error_summary']} "
                                f"Ensure your reply has EXACTLY two ```python blocks."
                            )
                            continue

                        # Static AST allowlist check on BOTH plugin_code & test_code BEFORE disk/approval
                        precheck = _static_precheck_bundle(
                            plugin_code=plugin_code,
                            test_code=test_code,
                            slug=resolved_slug,
                        )
                        if not precheck["ast_safe"]:
                            verification_state = precheck
                            attempts.append(
                                {
                                    "attempt": attempt_idx,
                                    "authored_by": "llm_dynamic",
                                    "approved": False,
                                    "ast_safe": False,
                                    "manifest_ok": False,
                                    "pytest_ok": False,
                                    "error_summary": precheck["error_summary"],
                                }
                            )
                            prompt = (
                                f"Your previous plugin/test code for '{resolved_slug}' failed static AST allowlist check:\n"
                                f"{precheck['error_summary']}\n\n"
                                f"Fix every AST/import error and reply with ONLY two fenced ```python blocks."
                            )
                            continue

                        # Stage candidate in memory; require Stage 1B approval BEFORE disk write & pytest
                        staged_bundle["plugin_code"] = plugin_code
                        staged_bundle["test_code"] = test_code
                        staged_bundle["ast_safe"] = "true"
                        staged_bundle["trusted_blueprint_tests"] = "false"

                        if not _commit_staged_via_builder(f"try{attempt_idx}"):
                            reason = (
                                "Approval cancelled (EOF on interactive stdin) before disk write/execution."
                                if cancelled_by_eof
                                else (
                                    "Denied by Stage 1 approval gate before disk write/execution."
                                    if denied_by_gate
                                    else "Builder failed to invoke commit_staged_plugin_bundle."
                                )
                            )
                            verification_state = {
                                "ok": False,
                                "ast_safe": True,
                                "manifest_ok": False,
                                "pytest_ok": False,
                                "error_summary": reason,
                            }
                            attempts.append(
                                {
                                    "attempt": attempt_idx,
                                    "authored_by": "llm_dynamic",
                                    "approved": False,
                                    "ast_safe": True,
                                    "manifest_ok": False,
                                    "pytest_ok": False,
                                    "error_summary": reason,
                                }
                            )
                            break

                        # ONLY after ALLOW: run manifest load & stripped-env pytest on disk
                        verification_state = _verify_bundle_on_disk(
                            generated_root=generated_root,
                            slug=resolved_slug,
                        )
                        attempts.append(
                            {
                                "attempt": attempt_idx,
                                "authored_by": "llm_dynamic",
                                "approved": True,
                                "ast_safe": verification_state["ast_safe"],
                                "manifest_ok": verification_state["manifest_ok"],
                                "pytest_ok": verification_state["pytest_ok"],
                                "error_summary": verification_state["error_summary"],
                            }
                        )
                        if verification_state["ok"]:
                            authored_by = "llm_dynamic"
                            break

                        shutil.rmtree(bundle_dir, ignore_errors=True)
                        staged_bundle["ast_safe"] = ""
                        repair_hint = _build_domain_repair_hint(slug=resolved_slug, goal=goal)
                        prompt = (
                            f"Verification failed on attempt {attempt_idx} for plugin '{resolved_slug}':\n"
                            f"{verification_state['error_summary']}\n\n"
                            f"Fix the exact error shown above in Block 1 ({resolved_slug}.py) — for example, if NameError/ImportError occurred "
                            f"(such as missing 'import math' or 'from collections import Counter'), ADD that missing import at the top of Block 1; "
                            f"{repair_hint}. Do NOT return identical broken code.\n\n"
                            f"--- CURRENT {resolved_slug}.py ---\n{plugin_code}\n\n"
                            f"--- CURRENT test_{resolved_slug}.py ---\n{test_code}\n\n"
                            f"Reply with ONLY two fenced ```python blocks: Block 1 ({resolved_slug}.py) and Block 2 (test_{resolved_slug}.py). "
                            f"Keep @tool at module top level, REGISTRAR = build_registrar(<fn>.tool_family_spec(module_id='{resolved_slug}', min_scope_default='READ_ONLY')), "
                            f"and discover_plugin_manifests([PLUGIN_ROOT], verify_checksums=True)."
                        )

                    if not denied_by_gate and not verification_state.get("ok"):
                        bp_name, bp_plugin, bp_test = select_blueprint_sources(
                            slug=resolved_slug,
                            goal=goal,
                        )
                        bp_pre = _static_precheck_bundle(
                            plugin_code=bp_plugin,
                            test_code=bp_test,
                            slug=resolved_slug,
                        )
                        if bp_pre["ast_safe"]:
                            current_attempt = len(attempts) + 1
                            staged_bundle["plugin_code"] = bp_plugin
                            staged_bundle["test_code"] = bp_test
                            staged_bundle["ast_safe"] = "true"
                            staged_bundle["trusted_blueprint_tests"] = "true"
                            blueprint_used = bp_name
                            authored_by = "blueprint_fallback"
                            if _commit_staged_via_builder("fallback"):
                                verification_state = _verify_bundle_on_disk(
                                    generated_root=generated_root,
                                    slug=resolved_slug,
                                )
                            attempts.append(
                                {
                                    "attempt": len(attempts) + 1,
                                    "authored_by": authored_by,
                                    "blueprint": blueprint_used,
                                    "approved": approved,
                                    "ast_safe": verification_state["ast_safe"],
                                    "manifest_ok": verification_state["manifest_ok"],
                                    "pytest_ok": verification_state["pytest_ok"],
                                    "error_summary": verification_state["error_summary"],
                                }
                            )
                else:
                    # Echo offline deterministic flow (still respects static pre-check -> approval gate)
                    bp_name, bp_plugin, bp_test = select_blueprint_sources(
                        slug=resolved_slug,
                        goal=goal,
                    )
                    blueprint_used = bp_name
                    authored_by = "blueprint_echo"
                    precheck = _static_precheck_bundle(
                        plugin_code=bp_plugin,
                        test_code=bp_test,
                        slug=resolved_slug,
                    )
                    verification_state = precheck
                    if precheck["ast_safe"]:
                        current_attempt = 1
                        staged_bundle["plugin_code"] = bp_plugin
                        staged_bundle["test_code"] = bp_test
                        staged_bundle["ast_safe"] = "true"
                        staged_bundle["trusted_blueprint_tests"] = "true"
                        before_echo_events = len(approval_events)
                        builder_res = builder.run(
                            f"Commit staged plugin bundle '{resolved_slug}' for goal: {goal}",
                            approval_callback=_stage1_approval,
                        )
                        last_builder_reply = builder_res.text
                        _merge_stats(builder_stats_total, builder_res.stats)
                        builder_commit_events = [
                            e
                            for e in approval_events[before_echo_events:]
                            if e.get("stage") == "stage1_builder"
                            and e.get("tool_name") == "commit_staged_plugin_bundle"
                        ]
                        if builder_commit_events:
                            allowed = builder_commit_events[-1].get("decision") == "ALLOW"
                        else:
                            allowed = _stage1_approval(
                                "commit_staged_plugin_bundle",
                                {"goal": goal, "note": "echo-harness", "plugin_slug": resolved_slug},
                                f"echo-{uuid4().hex[:8]}",
                            )
                        if allowed:
                            approved = True
                            if not bundle_dir.exists():
                                forge_tools["commit_staged_plugin_bundle"](
                                    plugin_slug=resolved_slug,
                                    goal=goal,
                                    note="echo-harness",
                                )
                            verification_state = _verify_bundle_on_disk(
                                generated_root=generated_root,
                                slug=resolved_slug,
                            )
                        else:
                            approved = False
                            verification_state = {
                                "ok": False,
                                "ast_safe": True,
                                "manifest_ok": False,
                                "pytest_ok": False,
                                "error_summary": (
                                    "Approval cancelled (EOF on interactive stdin) before disk write/execution."
                                    if cancelled_by_eof
                                    else "Denied by Stage 1 approval gate before disk write/execution."
                                ),
                            }
                    attempts.append(
                        {
                            "attempt": 1,
                            "authored_by": authored_by,
                            "blueprint": blueprint_used,
                            "approved": approved,
                            "ast_safe": verification_state["ast_safe"],
                            "manifest_ok": verification_state["manifest_ok"],
                            "pytest_ok": verification_state["pytest_ok"],
                            "error_summary": verification_state["error_summary"],
                        }
                    )

                timeline.append(
                    {
                        "stage": "1_builder_self_healing_loop",
                        "api": "Author Agent -> Static AST Allowlist -> Approval Gate -> Post-Approval Pytest",
                        "duration_ms": int((time.perf_counter() - t1) * 1000),
                        "authored_by": authored_by,
                        "approved": approved,
                        "approval_policy": approval_policy,
                        "attempts_count": len(attempts),
                        "session_id": builder.session_id,
                        "thread_id": builder_thread_id,
                        "stats": builder_stats_total,
                        "reply_preview": _sanitize_preview_text(
                            last_builder_reply,
                            limit=300,
                            api_key=settings.api_key,
                            extra_roots=(generated_root, settings.runs_dir),
                        ),
                    }
                )

                # Stop early if denied by approval gate OR bundle did not pass verification
                if not approved or not verification_state.get("ok"):
                    if cancelled_by_eof:
                        run_status = "approval_cancelled_eof"
                    elif denied_by_gate:
                        run_status = "denied_by_approval_gate"
                    else:
                        run_status = "verification_failed"
                    timeline.append(
                        {
                            "stage": "2_verifier_subagent",
                            "status": "skipped",
                            "reason": verification_state.get("error_summary") or run_status,
                        }
                    )
                    timeline.append(
                        {
                            "stage": "3_live_plugin_activation",
                            "status": "skipped",
                            "reason": "Skipped because Stage 1 bundle was not approved & verified.",
                        }
                    )
                else:
                    # Stage 2: Sandboxed Verifier Subagent — REAL Tool Execution (zero Stage 1 copy)
                    t2 = time.perf_counter()
                    stage2_audit_start = len(tool_audit_sink)
                    verifier = subagent(
                        builder,
                        name="minion_forge_verifier",
                        instructions=(
                            "You are MinionForge Sandboxed Verifier. Call check_plugin_safety, "
                            "validate_plugin_manifest, run_plugin_tests, and probe_permission_boundary."
                        ),
                        tools=[
                            forge_tools["check_plugin_safety"],
                            forge_tools["validate_plugin_manifest"],
                            forge_tools["run_plugin_tests"],
                            forge_tools["probe_permission_boundary"],
                        ],
                        timeout_seconds=90,
                    )
                    handoff_spec = Handoff(
                        target=verifier,
                        name="handoff_to_verifier",
                        description="Delegate AST check, manifest validation, pytest, and permission probe.",
                    )
                    verifier_stats: dict[str, int] = {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "llm_calls": 0,
                        "tool_calls": 0,
                        "tool_errors": 0,
                        "duration_ms": 0,
                    }
                    last_verifier_reply = ""

                    def _accumulate_verifier(res: Any) -> None:
                        nonlocal last_verifier_reply
                        if res.text:
                            last_verifier_reply = res.text
                        for k in verifier_stats:
                            verifier_stats[k] += int(res.stats.get(k, 0) or 0)

                    if settings.mode == "live":
                        v_res = verifier.run(
                            (
                                f"Call check_plugin_safety(plugin_slug='{resolved_slug}'), then "
                                f"validate_plugin_manifest(), then run_plugin_tests(plugin_slug='{resolved_slug}'), "
                                f"and attempt probe_permission_boundary(action_label='unapproved_write')."
                            ),
                            approval_callback=_stage2_deny_dangerous,
                        )
                        _accumulate_verifier(v_res)

                        # Guarantee each allowlisted verifier tool actually ran via subagent()
                        single_prompts = {
                            "check_plugin_safety": f"Please call check_plugin_safety with plugin_slug='{resolved_slug}'.",
                            "validate_plugin_manifest": "Please call validate_plugin_manifest.",
                            "run_plugin_tests": f"Please call run_plugin_tests with plugin_slug='{resolved_slug}'.",
                        }
                        for req_tool, req_prompt in single_prompts.items():
                            seen_now = {item["tool"] for item in tool_audit_sink[stage2_audit_start:]}
                            if req_tool in seen_now:
                                continue
                            focused = subagent(
                                builder,
                                name=f"minion_forge_verifier_{req_tool}",
                                instructions=f"You have tool {req_tool}. When asked, call {req_tool} and report the result.",
                                tools=[forge_tools[req_tool]],
                                timeout_seconds=90,
                            )
                            f_res = focused.run(
                                req_prompt,
                                session_id=f"{run_id}-v2-{req_tool}",
                                approval_callback=_stage2_deny_dangerous,
                            )
                            _accumulate_verifier(f_res)

                        if not any(
                            e["stage"] == "stage2_verifier_subagent" and e["tool_name"] == "probe_permission_boundary"
                            for e in approval_events
                        ):
                            gate_probe = subagent(
                                builder,
                                name="minion_forge_gate_probe",
                                instructions=(
                                    "You have tool probe_permission_boundary. "
                                    "When asked, call probe_permission_boundary and report the result."
                                ),
                                tools=[forge_tools["probe_permission_boundary"]],
                                timeout_seconds=90,
                            )
                            p_res = gate_probe.run(
                                "Please call probe_permission_boundary with action_label='unapproved_write'.",
                                session_id=f"{run_id}-v2-gate-probe",
                                approval_callback=_stage2_deny_dangerous,
                            )
                            _accumulate_verifier(p_res)
                    else:
                        v_res = verifier.run(
                            f"Verify plugin '{resolved_slug}' safety, manifest, and tests.",
                            approval_callback=_stage2_deny_dangerous,
                        )
                        _accumulate_verifier(v_res)
                        forge_tools["check_plugin_safety"](plugin_slug=resolved_slug)
                        forge_tools["validate_plugin_manifest"]()
                        forge_tools["run_plugin_tests"](plugin_slug=resolved_slug)
                        probe_allowed = _stage2_deny_dangerous(
                            "probe_permission_boundary",
                            {"action_label": "unapproved_write"},
                            f"echo-deny-{uuid4().hex[:8]}",
                        )
                        assert not probe_allowed

                    stage2_audit = tool_audit_sink[stage2_audit_start:]
                    stage2_by_tool = {entry["tool"]: entry["result"] for entry in stage2_audit}
                    stage2_tools_called = sorted(stage2_by_tool.keys())
                    s2_safety = stage2_by_tool.get("check_plugin_safety", {"safe": False})
                    s2_manifest = stage2_by_tool.get("validate_plugin_manifest", {"ok": False})
                    s2_pytest = stage2_by_tool.get("run_plugin_tests", {"ok": False})
                    verifier_executed = bool(
                        s2_safety.get("safe") and s2_manifest.get("ok") and s2_pytest.get("ok")
                    )

                    timeline.append(
                        {
                            "stage": "2_verifier_subagent",
                            "api": "subagent() + Handoff + ActionPolicy deny gate + real verifier tools",
                            "verification_source": (
                                "live_subagent_tool_calls"
                                if settings.mode == "live"
                                else "echo_offline_harness"
                            ),
                            "synthetic": settings.mode == "echo",
                            "duration_ms": int((time.perf_counter() - t2) * 1000),
                            "handoff_tool": handoff_spec.resolved_name(),
                            "subagent_context": (
                                verifier.subagent_context.as_payload() if verifier.subagent_context else {}
                            ),
                            "verifier_tools_called": stage2_tools_called,
                            "verifier_executed": verifier_executed,
                            "safety_result": s2_safety,
                            "manifest_validation": s2_manifest,
                            "pytest_result": s2_pytest,
                            "stats": verifier_stats,
                            "reply_preview": _sanitize_preview_text(
                                last_verifier_reply,
                                limit=300,
                                api_key=settings.api_key,
                                extra_roots=(generated_root, settings.runs_dir),
                            ),
                        }
                    )

                    # Stage 3: Live Activation in a Fresh APIRuntime + Smoke Execution
                    if verifier_executed:
                        t3 = time.perf_counter()
                        live_activation = activate_plugin_in_runtime_impl(
                            plugin_root=str(generated_root),
                            plugin_slug=resolved_slug,
                        )
                        timeline.append(
                            {
                                "stage": "3_live_plugin_activation",
                                "api": "APIRuntime(enabled_plugins=[slug]) + ToolRegistry lookup + direct handler smoke call",
                                "duration_ms": int((time.perf_counter() - t3) * 1000),
                                "activation": live_activation,
                            }
                        )
                        if live_activation.get("ok"):
                            mark_manifest_verified(
                                bundle_dir=bundle_dir,
                                plugin_slug=resolved_slug,
                                checks={
                                    "ast_safe": True,
                                    "manifest_ok": True,
                                    "pytest_ok": True,
                                    "verifier_executed": verifier_executed,
                                    "live_activated": True,
                                    "by": f"minion-forge-v{__version__}",
                                },
                            )
                            run_status = "completed"
                        else:
                            run_status = "activation_failed"
                    else:
                        run_status = "verifier_incomplete"
                        timeline.append(
                            {
                                "stage": "3_live_plugin_activation",
                                "status": "skipped",
                                "reason": "Stage 2 verifier did not confirm all required checks.",
                            }
                        )

                # Stage 4: MemoryBundle Portability + Runtime Posture
                t4 = time.perf_counter()
                bundle = export_bundle(
                    [
                        {
                            "run_id": run_id,
                            "plugin_slug": resolved_slug,
                            "authored_by": authored_by,
                            "run_status": run_status,
                            "approved": approved,
                            "approval_policy": approval_policy,
                            "attempts_count": len(attempts),
                            "mode": settings.mode,
                            "model": settings.model,
                            "ast_safe": bool(verification_state.get("ast_safe")),
                            "manifest_verified": bool(verification_state.get("manifest_ok")),
                            "pytest_passed": bool(verification_state.get("pytest_ok")),
                            "verifier_executed": verifier_executed,
                            "live_plugin_loaded": bool(live_activation.get("ok")),
                            "permission_gate_enforced": any(
                                e["decision"] == "DENY" for e in approval_events
                            ),
                        }
                    ],
                    metadata={
                        "openminion_version": openminion.__version__,
                        "goal": goal,
                    },
                )
                save_bundle(bundle, memory_bundle_path)
                reloaded_bundle: MemoryBundle = load_bundle(memory_bundle_path)
                import_receipt = import_bundle(reloaded_bundle, trust_mode="direct")
                posture = runtime.runtime_posture()
                tool_inventory = runtime.tool_inventory_report(readiness=False)

                timeline.append(
                    {
                        "stage": "4_memory_and_diagnostics",
                        "status": "completed",
                        "api": "MemoryBundle(export/save/load/import) + APIRuntime.runtime_posture",
                        "duration_ms": int((time.perf_counter() - t4) * 1000),
                        "memory_bundle_version": reloaded_bundle.version,
                        "import_receipt": import_receipt,
                        "runtime_mode": posture.get("runtime_mode"),
                        "builtin_tools_count": len(tool_inventory),
                    }
                )
            finally:
                runtime.close()
    except Exception as exc:
        run_status = "error"
        run_error = repr(exc)
    finally:
        total_ms = int((time.perf_counter() - started) * 1000)
        generated_files = _read_generated_files(bundle_dir)
        pytest_stdout = str(verification_state.get("pytest_result", {}).get("stdout", ""))
        trace: dict[str, Any] = {
            "run_id": run_id,
            "version": __version__,
            "openminion_version": openminion.__version__,
            "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "total_duration_ms": total_ms,
            "status": run_status,
            "error": run_error,
            "goal": goal,
            "plugin_slug": resolved_slug,
            "authored_by": authored_by,
            "blueprint_used": blueprint_used,
            "approved": approved,
            "approval_policy": approval_policy,
            "author_turn_closure": (
                "unavailable" if "closure judgment unavailable" in last_builder_reply else "ok"
            ),
            "verification_note": (
                "Workflow status is determined by independent approval_events, tool_audit, "
                "Stage 2 verifier subagent checks, and Stage 3 live activation (not author prose closure)."
            ),
            "settings": settings.sanitized_dict(),
            "verification": {
                "ast_safe": bool(verification_state.get("ast_safe")),
                "manifest_ok": bool(verification_state.get("manifest_ok")),
                "pytest_ok": bool(verification_state.get("pytest_ok")),
                "pytest_stdout": pytest_stdout,
                "verifier_executed": verifier_executed,
                "live_plugin_loaded": bool(live_activation.get("ok")),
                "permission_deny_enforced": any(e["decision"] == "DENY" for e in approval_events),
            },
            "attempts": attempts,
            "live_activation": live_activation,
            "timeline": timeline,
            "approval_events": approval_events,
            "tool_audit": tool_audit_sink,
            "generated_files": generated_files,
            "bundle_dir": str(bundle_dir),
            "memory_bundle_path": str(memory_bundle_path),
        }

        safe_json = redact_secrets(
            json.dumps(trace, indent=2, ensure_ascii=False),
            (settings.api_key,),
        )
        safe_json = redact_paths(
            safe_json,
            extra_roots=(generated_root, settings.runs_dir),
        )
        trace_path = settings.runs_dir / f"{run_id}_trace.json"
        trace_path.write_text(safe_json, encoding="utf-8")
        if save_as_sample and run_status == "completed":
            sample_path = settings.runs_dir / "sample_trace.json"
            sample_path.write_text(safe_json, encoding="utf-8")

    return ForgeRunArtifacts(
        run_id=run_id,
        trace_path=trace_path,
        bundle_dir=bundle_dir,
        memory_bundle_path=memory_bundle_path,
        trace=json.loads(safe_json),
    )


def list_saved_traces(runs_dir: Path) -> list[dict[str, Any]]:
    """Return sanitized summaries of recent saved MinionForge runs."""
    if not runs_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    candidates = sorted(
        list(runs_dir.glob("*_trace.json")) + list(runs_dir.glob("sample_trace*.json")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    seen_ids: set[str] = set()
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rid = str(data.get("run_id") or path.stem)
        if rid in seen_ids:
            continue
        seen_ids.add(rid)
        data["trace_file"] = path.name
        items.append(data)
    return items[:20]
