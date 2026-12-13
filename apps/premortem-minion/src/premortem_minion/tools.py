"""OpenMinion @tool definitions for sandboxed reading, chaos attacks, patching, and memory."""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable

import httpx
from openminion import MemoryBundle, tool

from premortem_minion.demo_target.billing_api import (
    DemoTargetServer,
    PulsePayApp,
    create_in_process_transport,
    load_app_from_file,
)
from premortem_minion.models import AttackResult, AttackScenario, CrashEvidence
from premortem_minion.security import (
    ApprovalGate,
    resolve_sandbox_path,
    validate_loopback_url,
)
from premortem_minion.telemetry import SDKTelemetryRecorder


@dataclass
class ChaosWorkspaceContext:
    """Shared state and safety guards bound into the OpenMinion agent tools."""

    working_target_dir: Path
    memory_dir: Path
    approval_gate: ApprovalGate
    telemetry: SDKTelemetryRecorder
    transport_mode: str = "auto"  # "auto" | "http" | "in-process"
    target_filename: str = "billing_api.py"
    effective_transport: str = "pending"
    before_evidence: CrashEvidence | None = field(default=None, repr=False)
    after_evidence: CrashEvidence | None = field(default=None, repr=False)
    _active_server: DemoTargetServer | None = field(default=None, repr=False)
    _active_app: PulsePayApp | None = field(default=None, repr=False)

    def start_or_reload_target(self) -> str:
        """Load the current working copy of the target app and start loopback HTTP if possible."""
        self.stop_target()
        target_path = resolve_sandbox_path(self.working_target_dir, self.target_filename)
        app = load_app_from_file(target_path)
        self._active_app = app
        if self.transport_mode == "in-process":
            self.effective_transport = "in-process"
            return "http://127.0.0.1:8000"

        server = DemoTargetServer(app, host="127.0.0.1")
        try:
            url = server.start()
        except OSError as exc:
            if self.transport_mode == "http":
                raise
            self.telemetry.record_runtime_event(
                name="loopback_socket_fallback",
                status="fallback_in_process",
                details={"reason": str(exc)},
            )
            self.effective_transport = "in-process"
            return "http://127.0.0.1:8000"

        self._active_server = server
        self.effective_transport = "http"
        return url

    def stop_target(self) -> None:
        if self._active_server is not None:
            self._active_server.stop()
            self._active_server = None

    def make_client(self, base_url: str) -> httpx.Client:
        if self.effective_transport == "in-process":
            if self._active_app is None:
                target_path = resolve_sandbox_path(
                    self.working_target_dir, self.target_filename
                )
                self._active_app = load_app_from_file(target_path)
            return httpx.Client(
                transport=create_in_process_transport(self._active_app),
                base_url=base_url,
                timeout=5.0,
            )
        return httpx.Client(base_url=base_url, trust_env=False, timeout=5.0)


def _execute_single_scenario(
    ctx: ChaosWorkspaceContext,
    base_url: str,
    scenario: AttackScenario,
) -> AttackResult:
    started = time.perf_counter()

    def _fire_once(barrier: threading.Barrier | None) -> tuple[int, str]:
        if barrier is not None:
            barrier.wait(timeout=3.0)
        with ctx.make_client(base_url) as client:
            if scenario.method == "GET":
                resp = client.get(scenario.endpoint)
            else:
                resp = client.post(scenario.endpoint, json=scenario.payload)
            return resp.status_code, resp.text[:300]

    def _run_batch() -> list[tuple[int, str]]:
        if scenario.concurrency <= 1:
            return [_fire_once(None)]
        barrier = threading.Barrier(scenario.concurrency)
        with ThreadPoolExecutor(max_workers=scenario.concurrency) as pool:
            futures = [pool.submit(_fire_once, barrier) for _ in range(scenario.concurrency)]
            return [f.result(timeout=10.0) for f in futures]

    try:
        outcomes = _run_batch()
    except httpx.ConnectError as exc:
        if ctx.transport_mode == "auto" and ctx.effective_transport == "http":
            ctx.telemetry.record_runtime_event(
                name="loopback_connect_fallback",
                status="fallback_in_process",
                details={"reason": str(exc)},
            )
            ctx.effective_transport = "in-process"
            outcomes = _run_batch()
        else:
            raise

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    codes = [code for code, _ in outcomes]
    samples = [body[:60] for _, body in outcomes[:1]]

    vulnerable = False
    reasons: list[str] = []
    if any(code >= 500 for code in codes):
        vulnerable = True
        reasons.append(f"HTTP 5xx ({codes})")
    if scenario.concurrency > 1:
        success_count = sum(1 for code in codes if 200 <= code < 300)
        if success_count > 1:
            vulnerable = True
            reasons.append(
                f"Race: {success_count}/{scenario.concurrency} succeeded ({codes})"
            )
    else:
        for code in codes:
            if code not in scenario.expected_safe_status:
                vulnerable = True
                reasons.append(
                    f"Status {code} not in {scenario.expected_safe_status}"
                )

    failure_summary = (
        "; ".join(reasons)
        if vulnerable
        else f"Safe ({codes})"
    )
    return AttackResult(
        scenario_id=scenario.id,
        title=scenario.title,
        endpoint=scenario.endpoint,
        concurrency=scenario.concurrency,
        status_codes=codes,
        vulnerable=vulnerable,
        failure_summary=failure_summary,
        response_samples=samples,
        latency_ms=round(elapsed_ms, 2),
    )


def build_agent_tools(ctx: ChaosWorkspaceContext) -> dict[str, Callable[..., Any]]:
    """Construct the set of OpenMinion @tool-decorated callables bound to ``ctx``."""

    @tool(min_scope="READ_ONLY", idempotent=True, tags=("premortem", "read"))
    def list_target_files(subdir: str = "") -> str:
        """List files inside the sandboxed working target directory."""
        started = time.perf_counter()
        try:
            root = ctx.working_target_dir.resolve(strict=True)
            base = root
            if subdir.strip():
                candidate = (root / subdir.strip()).resolve(strict=True)
                if candidate != root and not candidate.is_relative_to(root):
                    raise ValueError("Subdirectory escapes sandbox root")
                base = candidate
            files = sorted(
                str(p.relative_to(root))
                for p in base.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts
            )
            ctx.telemetry.record_tool_call(
                tool_name="list_target_files",
                scope="READ_ONLY",
                idempotent=True,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=True,
                summary=f"Listed {len(files)} file(s)",
            )
            return json.dumps({"files": files})
        except Exception as exc:
            ctx.telemetry.record_tool_call(
                tool_name="list_target_files",
                scope="READ_ONLY",
                idempotent=True,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=False,
                summary=str(exc),
            )
            raise

    @tool(min_scope="READ_ONLY", idempotent=True, tags=("premortem", "read"))
    def read_target_source(
        relative_path: str,
        start_line: int = 1,
        end_line: int = 0,
    ) -> str:
        """Read a source file (or 1-based line slice) inside the sandboxed directory."""
        started = time.perf_counter()
        try:
            safe_path = resolve_sandbox_path(ctx.working_target_dir, relative_path)
            content = safe_path.read_text(encoding="utf-8")
            if start_line > 1 or end_line > 0:
                lines = content.splitlines()
                s_idx = max(0, start_line - 1)
                e_idx = len(lines) if end_line <= 0 else min(len(lines), end_line)
                content = "\n".join(lines[s_idx:e_idx])
            ctx.telemetry.record_tool_call(
                tool_name="read_target_source",
                scope="READ_ONLY",
                idempotent=True,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=True,
                summary=f"Read {relative_path} ({len(content)} chars)",
            )
            return content
        except Exception as exc:
            ctx.telemetry.record_tool_call(
                tool_name="read_target_source",
                scope="READ_ONLY",
                idempotent=True,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=False,
                summary=str(exc),
            )
            raise

    @tool(dangerous=True, idempotent=False, tags=("premortem", "chaos"))
    def fire_chaos_attack(target_url: str, scenarios_json: str) -> str:
        """Execute HTTP fault-injection scenarios against a loopback target URL."""
        started = time.perf_counter()
        try:
            validated_url = validate_loopback_url(target_url)
            ctx.approval_gate.authorize_or_raise(
                "fire_chaos_attack",
                {"target_url": validated_url, "scenarios_json": scenarios_json[:120]},
                "tool:fire_chaos_attack",
            )
            raw_scenarios = json.loads(scenarios_json)
            scenarios = [AttackScenario.model_validate(item) for item in raw_scenarios]
            results = [
                _execute_single_scenario(ctx, validated_url, scenario)
                for scenario in scenarios
            ]
            evidence = CrashEvidence(
                target_url=validated_url,
                transport_mode=ctx.effective_transport,
                total_scenarios=len(results),
                vulnerabilities_found=sum(1 for r in results if r.vulnerable),
                results=results,
            )
            if ctx.before_evidence is None:
                ctx.before_evidence = evidence
            else:
                ctx.after_evidence = evidence
            ctx.telemetry.record_tool_call(
                tool_name="fire_chaos_attack",
                scope="WRITE_SAFE_DANGEROUS",
                idempotent=False,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=True,
                summary=(
                    f"Executed {len(results)} scenarios on {validated_url}; "
                    f"vulnerabilities_found={evidence.vulnerabilities_found}"
                ),
            )
            serialized = evidence.model_dump_json()
            if len(serialized) > 950:
                compact = evidence.model_copy(
                    update={
                        "results": [
                            r.model_copy(update={"response_samples": []})
                            for r in evidence.results
                        ]
                    }
                )
                serialized = compact.model_dump_json()
            return serialized
        except Exception as exc:
            ctx.telemetry.record_tool_call(
                tool_name="fire_chaos_attack",
                scope="WRITE_SAFE_DANGEROUS",
                idempotent=False,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=False,
                summary=str(exc),
            )
            raise

    @tool(dangerous=True, idempotent=False, tags=("premortem", "patch"))
    def apply_target_patch(
        relative_path: str,
        patched_content: str = "",
        edits_json: str = "",
    ) -> str:
        """Validate Python syntax via ast.parse and write a patch inside the sandbox."""
        started = time.perf_counter()
        try:
            safe_path = resolve_sandbox_path(ctx.working_target_dir, relative_path)
            if edits_json.strip():
                updated = safe_path.read_text(encoding="utf-8")
                edits = json.loads(edits_json)
                for edit in edits:
                    old_txt = str(edit["old"])
                    new_txt = str(edit["new"])
                    if old_txt not in updated:
                        raise ValueError(f"Target snippet not found in {relative_path}: {old_txt[:60]!r}")
                    updated = updated.replace(old_txt, new_txt, 1)
                final_content = updated
            elif patched_content:
                final_content = patched_content
            else:
                raise ValueError("Either patched_content or edits_json must be provided")

            ctx.approval_gate.authorize_or_raise(
                "apply_target_patch",
                {"relative_path": relative_path, "bytes": len(final_content)},
                "tool:apply_target_patch",
            )
            if safe_path.suffix == ".py":
                ast.parse(final_content, filename=str(safe_path))
            safe_path.write_text(final_content, encoding="utf-8")
            reloaded_url = ""
            if ctx.effective_transport != "pending":
                reloaded_url = ctx.start_or_reload_target()
            ctx.telemetry.record_tool_call(
                tool_name="apply_target_patch",
                scope="WRITE_SAFE_DANGEROUS",
                idempotent=False,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=True,
                summary=f"Patched {relative_path} ({len(final_content)} chars)",
            )
            return json.dumps(
                {
                    "patched": True,
                    "relative_path": relative_path,
                    "bytes": len(final_content),
                    "reloaded_url": reloaded_url,
                }
            )
        except Exception as exc:
            ctx.telemetry.record_tool_call(
                tool_name="apply_target_patch",
                scope="WRITE_SAFE_DANGEROUS",
                idempotent=False,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                ok=False,
                summary=str(exc),
            )
            raise

    @tool(idempotent=True, tags=("premortem", "memory"))
    def store_memory_bundle(phase: str, payload_json: str) -> str:
        """Persist phase evidence into an OpenMinion MemoryBundle artifact."""
        started = time.perf_counter()
        safe_name = f"memory_{phase.strip().replace('/', '_')}.json"
        safe_path = resolve_sandbox_path(ctx.memory_dir, safe_name)
        parsed = json.loads(payload_json)
        bundle = MemoryBundle(
            items=[{"phase": phase, "data": parsed}],
            metadata={"source": "premortem_minion", "phase": phase},
        )
        safe_path.write_text(bundle.to_json(), encoding="utf-8")
        ctx.telemetry.record_memory_op(
            operation="store_memory_bundle",
            phase=phase,
            item_count=len(bundle.items),
        )
        ctx.telemetry.record_tool_call(
            tool_name="store_memory_bundle",
            scope="WRITE_SAFE",
            idempotent=True,
            duration_ms=(time.perf_counter() - started) * 1000.0,
            ok=True,
            summary=f"Stored MemoryBundle for phase={phase}",
        )
        return json.dumps({"stored": True, "phase": phase, "version": bundle.version})

    @tool(min_scope="READ_ONLY", idempotent=True, tags=("premortem", "memory"))
    def load_memory_bundle(phase: str) -> str:
        """Load previously persisted phase evidence from an OpenMinion MemoryBundle."""
        started = time.perf_counter()
        safe_name = f"memory_{phase.strip().replace('/', '_')}.json"
        safe_path = resolve_sandbox_path(ctx.memory_dir, safe_name)
        bundle = MemoryBundle.from_json(safe_path.read_text(encoding="utf-8"))
        ctx.telemetry.record_memory_op(
            operation="load_memory_bundle",
            phase=phase,
            item_count=len(bundle.items),
        )
        ctx.telemetry.record_tool_call(
            tool_name="load_memory_bundle",
            scope="READ_ONLY",
            idempotent=True,
            duration_ms=(time.perf_counter() - started) * 1000.0,
            ok=True,
            summary=f"Loaded MemoryBundle for phase={phase}",
        )
        return bundle.to_json()

    return {
        "list_target_files": list_target_files,
        "read_target_source": read_target_source,
        "fire_chaos_attack": fire_chaos_attack,
        "apply_target_patch": apply_target_patch,
        "store_memory_bundle": store_memory_bundle,
        "load_memory_bundle": load_memory_bundle,
    }
