"""Provider factory supporting live OpenMinion providers and deterministic local replay."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import time
from typing import Any, Iterator

from openminion import APIRuntime
from openminion.base.config import ConfigManager
from openminion.modules.llm.contracts.adapter import (
    ProviderAdapterResult,
    adapter_result_to_llm_response,
)
from openminion.modules.llm.interfaces import LLM_RESPONSE_INTERFACE_VERSION
from openminion.modules.llm.providers.contract import PROVIDER_INTERFACE_VERSION
from openminion.modules.llm.providers.factory import (
    RuntimeLLMHandle,
    build_runtime_llm_handle as _orig_build_runtime_llm_handle,
)
from openminion.modules.llm.schemas import (
    LLMRequest,
    LLMResponse,
    Message,
    ToolCall,
    UsageInfo,
)

from premortem_minion.models import (
    AttackScenario,
    ChaosAttackPlan,
    CrashEvidence,
    PatchProposal,
    VerificationSummary,
)
from premortem_minion.telemetry import SDKTelemetryRecorder


def _extract_role_and_context(request: LLMRequest) -> tuple[str, dict[str, Any]]:
    sys_text = "\n".join(
        m.content for m in request.messages if m.role == "system" and m.content
    )
    ctx_data: dict[str, Any] = {}
    for msg in request.messages:
        if msg.role != "user" or not msg.content:
            continue
        stripped = msg.content.strip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    ctx_data = parsed
            except json.JSONDecodeError:
                continue
    return sys_text, ctx_data


def _unwrap_tool_output(raw: str) -> str:
    """Unwrap OpenMinion's ``{"outputs": {"data": ...}}`` tool envelope when present."""
    text = (raw or "").strip()
    if not text.startswith("{"):
        return raw
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return raw
    if isinstance(parsed, dict):
        if "outputs" in parsed and isinstance(parsed["outputs"], dict):
            inner = parsed["outputs"].get("data")
            if isinstance(inner, str):
                return inner
            if inner is not None:
                return json.dumps(inner)
        if "data" in parsed and isinstance(parsed["data"], str):
            return parsed["data"]
    return raw


def _tool_outputs(request: LLMRequest) -> list[str]:
    return [
        _unwrap_tool_output(m.content)
        for m in request.messages
        if m.role == "tool" and m.content
    ]


def _tool_names_called(request: LLMRequest) -> list[str]:
    names: list[str] = []
    for msg in request.messages:
        if msg.role == "assistant" and msg.tool_calls:
            for tc in msg.tool_calls:
                names.append(tc.name)
    return names


def _build_surgical_edits() -> list[dict[str, str]]:
    """Return minimal surgical search-and-replace edits for PulsePay billing_api.py."""
    return [
        {
            "old": "        self.webhooks: list[dict[str, Any]] = []",
            "new": "        self.webhooks: list[dict[str, Any]] = []\n        self._charge_lock = threading.Lock()",
        },
        {
            "old": (
                "        total_qty = sum(int(item[\"quantity\"]) for item in items)\n"
                "        discounted_total = int(round(total_cents * (1.0 - discount_pct / 100.0)))\n"
                "        avg_unit_cents = discounted_total / total_qty"
            ),
            "new": (
                "        if not isinstance(items, list) or not items:\n"
                "            return _json_response(400, {\"error\": \"items_required\"})\n"
                "        total_qty = sum(int(item[\"quantity\"]) for item in items)\n"
                "        if total_qty <= 0:\n"
                "            return _json_response(400, {\"error\": \"total_quantity_must_be_positive\"})\n"
                "        discounted_total = int(round(total_cents * (1.0 - discount_pct / 100.0)))\n"
                "        avg_unit_cents = discounted_total / total_qty"
            ),
        },
        {
            "old": (
                "        event_type = payload.get(\"event\")\n"
                "        data = payload[\"data\"]\n"
                "        amount_cents = int(data[\"amount_cents\"])"
            ),
            "new": (
                "        if not isinstance(payload, dict):\n"
                "            return _json_response(400, {\"error\": \"invalid_webhook_payload\"})\n"
                "        event_type = payload.get(\"event\")\n"
                "        data = payload.get(\"data\")\n"
                "        if not isinstance(data, dict) or \"amount_cents\" not in data:\n"
                "            return _json_response(400, {\"error\": \"invalid_webhook_data\"})\n"
                "        amount_cents = int(data[\"amount_cents\"])"
            ),
        },
        {
            "old": (
                "        amount_cents = int(payload.get(\"amount_cents\", 0))\n"
                "        self.balance_cents -= amount_cents"
            ),
            "new": (
                "        amount_cents = int(payload.get(\"amount_cents\", 0))\n"
                "        if amount_cents <= 0:\n"
                "            return _json_response(400, {\"error\": \"refund_amount_must_be_positive\"})\n"
                "        self.balance_cents -= amount_cents"
            ),
        },
        {
            "old": (
                "        if idempotency_key in self.processed_keys:\n"
                "            return _json_response(\n"
                "                409,\n"
                "                {\n"
                "                    \"error\": \"duplicate_idempotency_key\",\n"
                "                    \"existing_charge\": self.processed_keys[idempotency_key],\n"
                "                },\n"
                "            )\n\n"
                "        # Simulate realistic ledger/gateway check latency opening TOCTOU window\n"
                "        time.sleep(0.03)\n"
                "        charge_record = {\n"
                "            \"charge_id\": f\"chg_{len(self.charges) + 1}\",\n"
                "            \"idempotency_key\": idempotency_key,\n"
                "            \"amount_cents\": amount_cents,\n"
                "        }\n"
                "        self.charges.append(charge_record)\n"
                "        self.processed_keys[idempotency_key] = charge_record\n"
                "        self.balance_cents += amount_cents\n"
                "        return _json_response(\n"
                "            200,\n"
                "            {\n"
                "                \"charged\": True,\n"
                "                \"charge\": charge_record,\n"
                "                \"charge_count\": len(self.charges),\n"
                "                \"balance_cents\": self.balance_cents,\n"
                "            },\n"
                "        )"
            ),
            "new": (
                "        with self._charge_lock:\n"
                "            if idempotency_key in self.processed_keys:\n"
                "                return _json_response(\n"
                "                    409,\n"
                "                    {\n"
                "                        \"error\": \"duplicate_idempotency_key\",\n"
                "                        \"existing_charge\": self.processed_keys[idempotency_key],\n"
                "                    },\n"
                "                )\n\n"
                "            time.sleep(0.03)\n"
                "            charge_record = {\n"
                "                \"charge_id\": f\"chg_{len(self.charges) + 1}\",\n"
                "                \"idempotency_key\": idempotency_key,\n"
                "                \"amount_cents\": amount_cents,\n"
                "            }\n"
                "            self.charges.append(charge_record)\n"
                "            self.processed_keys[idempotency_key] = charge_record\n"
                "            self.balance_cents += amount_cents\n"
                "            return _json_response(\n"
                "                200,\n"
                "                {\n"
                "                    \"charged\": True,\n"
                "                    \"charge\": charge_record,\n"
                "                    \"charge_count\": len(self.charges),\n"
                "                    \"balance_cents\": self.balance_cents,\n"
                "                },\n"
                "            )"
            ),
        },
    ]


def _build_surgical_patch(original_source: str) -> str:
    """Produce a minimal, targeted patch fixing all 4 bugs in PulsePay billing_api.py."""
    patched = original_source
    for edit in _build_surgical_edits():
        patched = patched.replace(edit["old"], edit["new"])
    return patched


def _infer_scenarios_from_source(source: str, target_file: str) -> list[AttackScenario]:
    scenarios: list[AttackScenario] = []
    if "/orders/quote" in source or "_handle_order_quote" in source:
        scenarios.append(
            AttackScenario(
                id="atk-01-quote-divzero",
                title="Empty Cart Division-by-Zero Crash",
                target_file=target_file,
                method="POST",
                endpoint="/orders/quote",
                payload={"items": [], "discount_pct": 10},
                concurrency=1,
                expected_safe_status=[400, 422],
                bug_category="ZeroDivisionError / Unchecked Denominator",
                rationale="Empty items list leaves total_qty=0 and crashes discounted_total / total_qty.",
            )
        )
    if "/webhooks/payment" in source or "_handle_payment_webhook" in source:
        scenarios.append(
            AttackScenario(
                id="atk-02-webhook-null",
                title="Malformed Null Webhook Data Crash",
                target_file=target_file,
                method="POST",
                endpoint="/webhooks/payment",
                payload={"event": "payment.succeeded", "data": None},
                concurrency=1,
                expected_safe_status=[400, 422],
                bug_category="Null Dereference / TypeError",
                rationale="Webhook handler subscripts payload['data']['amount_cents'] when data is null.",
            )
        )
    if "/refunds" in source or "_handle_refund" in source:
        scenarios.append(
            AttackScenario(
                id="atk-03-negative-refund",
                title="Negative Refund Balance Manipulation",
                target_file=target_file,
                method="POST",
                endpoint="/refunds",
                payload={"order_id": "ord_901", "amount_cents": -5000},
                concurrency=1,
                expected_safe_status=[400, 422],
                bug_category="Missing Business-Logic Validation",
                rationale="Negative refund amount passes through and inflates service balance.",
            )
        )
    if "/charges" in source or "_handle_charge" in source:
        scenarios.append(
            AttackScenario(
                id="atk-04-charge-race",
                title="Concurrent Replay Double-Charge Race",
                target_file=target_file,
                method="POST",
                endpoint="/charges",
                payload={"idempotency_key": "idem_chaos_burst_01", "amount_cents": 2500},
                concurrency=3,
                expected_safe_status=[200, 409],
                bug_category="TOCTOU Concurrency Race Condition",
                rationale="Idempotency check and ledger insert are not protected by a mutex lock.",
            )
        )
    return scenarios


class DeterministicChaosProvider:
    """Offline deterministic provider conforming to OpenMinion's Provider contract.

    Drives genuine OpenMinion ``Agent`` tool-calling loops, ``ApprovalGate`` checks,
    ``MemoryBundle`` reads/writes, and ``subagent``/``Handoff`` delegation without
    requiring external API keys.
    """

    name = "echo"
    contract_version = LLM_RESPONSE_INTERFACE_VERSION
    provider_interface_version = PROVIDER_INTERFACE_VERSION

    def __init__(self) -> None:
        self._call_counter = 0

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"tc_det_{self._call_counter}"

    def _tool_response(self, tool_name: str, arguments: dict[str, Any]) -> LLMResponse:
        tc = ToolCall(id=self._next_call_id(), name=tool_name, arguments=arguments)
        return adapter_result_to_llm_response(
            ProviderAdapterResult(
                provider=self.name,
                model="deterministic-chaos-v1",
                output_text="",
                assistant_messages=[Message(role="assistant", tool_calls=[tc])],
                tool_calls=[tc],
                usage=UsageInfo(input_tokens=64, output_tokens=32, total_tokens=96),
                latency_ms=2,
                finish_reason="tool_calls",
            )
        )

    def _final_response(self, text: str) -> LLMResponse:
        return adapter_result_to_llm_response(
            ProviderAdapterResult(
                provider=self.name,
                model="deterministic-chaos-v1",
                output_text=text,
                assistant_messages=[Message(role="assistant", content=text)],
                tool_calls=[],
                usage=UsageInfo(input_tokens=120, output_tokens=90, total_tokens=210),
                latency_ms=2,
                finish_reason="stop",
            )
        )

    def _handle_internal_submit_output(self, request: LLMRequest) -> LLMResponse | None:
        tools = request.tools or []
        if len(tools) != 1 or tools[0].name != "submit_output":
            return None
        schema = tools[0].input_schema or {}
        title = str(schema.get("title", "") or "")
        purpose = str(request.metadata.get("purpose", "") or "")

        if title == "FreshnessContract" or purpose == "freshness_classify":
            return self._tool_response(
                "submit_output",
                {
                    "intent": "local_chaos_engineering",
                    "domain": "general",
                    "time_sensitive": False,
                    "needs_live_data": False,
                    "needs_sources": False,
                    "needs_exact_date": False,
                    "answer_mode": "local_only",
                    "reason": "Local sandboxed code and loopback service analysis.",
                },
            )
        if title == "FinalizationStatus":
            return self._tool_response(
                "submit_output",
                {
                    "status": "final_answer",
                    "reasoning": "Tool calls completed and structured output produced.",
                },
            )
        if title == "ClosureJudgment" or purpose == "judge":
            return self._tool_response(
                "submit_output",
                {
                    "satisfied": True,
                    "reason": "Turn satisfied with verified tool evidence.",
                    "next_action": "close",
                },
            )
        return self._tool_response("submit_output", {"satisfied": True, "next_action": "close"})

    def complete(self, request: LLMRequest, config: dict[str, Any]) -> LLMResponse:
        del config
        internal_resp = self._handle_internal_submit_output(request)
        if internal_resp is not None:
            return internal_resp

        sys_text, ctx_data = _extract_role_and_context(request)
        called = _tool_names_called(request)
        outputs = _tool_outputs(request)
        available_tools = {t.name for t in (request.tools or [])}

        # Check if any tool failed/blocked so we fail cleanly rather than looping
        if outputs:
            last_out = outputs[-1]
            if '"status": "blocked"' in last_out or "denied" in last_out.lower() and '"error"' in last_out:
                return self._final_response(json.dumps({"blocked": True, "detail": last_out}))

        if "ROLE:SABOTEUR" in sys_text:
            if "list_target_files" not in called and "list_target_files" in available_tools:
                return self._tool_response("list_target_files", {})
            if "read_target_source" not in called and "read_target_source" in available_tools:
                files_data = json.loads(outputs[0]) if outputs else {"files": ["billing_api.py"]}
                target_file = next(
                    (f for f in files_data.get("files", []) if f.endswith(".py") and "__init__" not in f),
                    "billing_api.py",
                )
                return self._tool_response(
                    "read_target_source",
                    {"relative_path": target_file, "start_line": 88, "end_line": 120},
                )
            read_count = called.count("read_target_source")
            if read_count == 1 and "read_target_source" in available_tools:
                return self._tool_response(
                    "read_target_source",
                    {"relative_path": "billing_api.py", "start_line": 121, "end_line": 155},
                )
            source = "\n".join(outputs[1:])
            scenarios = _infer_scenarios_from_source(source, "billing_api.py")
            plan = ChaosAttackPlan(
                target_service="PulsePay Webhook & Order Service",
                inspected_files=["billing_api.py"],
                scenarios=scenarios,
            )
            return self._final_response(plan.model_dump_json())

        if "ROLE:BREAKER" in sys_text:
            if "fire_chaos_attack" not in called and "fire_chaos_attack" in available_tools:
                return self._tool_response(
                    "fire_chaos_attack",
                    {
                        "target_url": ctx_data["target_url"],
                        "scenarios_json": json.dumps(ctx_data["scenarios"]),
                    },
                )
            evidence_json = outputs[0]
            if "store_memory_bundle" not in called and "store_memory_bundle" in available_tools:
                return self._tool_response(
                    "store_memory_bundle",
                    {"phase": "before_patch", "payload_json": evidence_json},
                )
            return self._final_response(evidence_json)

        if "ROLE:REVERIFY" in sys_text:
            if "fire_chaos_attack" not in called and "fire_chaos_attack" in available_tools:
                return self._tool_response(
                    "fire_chaos_attack",
                    {
                        "target_url": ctx_data["target_url"],
                        "scenarios_json": json.dumps(ctx_data["scenarios"]),
                    },
                )
            evidence = CrashEvidence.model_validate_json(outputs[0])
            summary = VerificationSummary(
                target_url=evidence.target_url,
                total_scenarios=evidence.total_scenarios,
                vulnerabilities_remaining=evidence.vulnerabilities_found,
                passed=evidence.vulnerabilities_found == 0,
                results=evidence.results,
            )
            if "store_memory_bundle" not in called and "store_memory_bundle" in available_tools:
                return self._tool_response(
                    "store_memory_bundle",
                    {"phase": "after_patch", "payload_json": summary.model_dump_json()},
                )
            return self._final_response(summary.model_dump_json())

        if "ROLE:SURGEON" in sys_text:
            if "load_memory_bundle" not in called and "load_memory_bundle" in available_tools:
                return self._tool_response("load_memory_bundle", {"phase": "before_patch"})
            if "read_target_source" not in called and "read_target_source" in available_tools:
                return self._tool_response(
                    "read_target_source",
                    {"relative_path": "billing_api.py", "start_line": 45, "end_line": 60},
                )
            if "apply_target_patch" not in called and "apply_target_patch" in available_tools:
                return self._tool_response(
                    "apply_target_patch",
                    {
                        "relative_path": "billing_api.py",
                        "edits_json": json.dumps(_build_surgical_edits()),
                    },
                )

            proposal = PatchProposal(
                target_file="billing_api.py",
                summary=(
                    "Guarded empty/zero-qty denominator in /orders/quote, validated webhook "
                    "data dict in /webhooks/payment, rejected non-positive refunds in /refunds, "
                    "and serialized idempotency ledger checks with threading.Lock in /charges."
                ),
                patched_bugs=[
                    "atk-01-quote-divzero",
                    "atk-02-webhook-null",
                    "atk-03-negative-refund",
                    "atk-04-charge-race",
                ],
                reverification_passed=False,
                remaining_vulnerabilities=0,
                post_patch_results=[],
            )
            return self._final_response(proposal.model_dump_json())

        return self._final_response("DeterministicChaosProvider: unhandled role")

    def list_models(self, config: dict[str, Any]) -> list[str]:
        del config
        return ["deterministic-chaos-v1"]

    def healthcheck(self, config: dict[str, Any]) -> dict[str, Any]:
        del config
        return {"ok": True, "provider": self.name, "mode": "deterministic"}


@contextmanager
def deterministic_provider_context(
    provider: DeterministicChaosProvider,
) -> Iterator[None]:
    """Register ``provider`` inside every LLMCTL created during deterministic runs."""
    import openminion.api.core.infrastructure as infra_mod
    import openminion.api.core.profiles as profiles_mod
    import openminion.modules.llm.providers.factory as factory_mod

    def _wrapped_build_handle(
        config: Any,
        logger: Any,
        *,
        provider_runtime_mode: str | None = None,
        registry: object | None = None,
    ) -> RuntimeLLMHandle:
        handle = _orig_build_runtime_llm_handle(
            config,
            logger,
            provider_runtime_mode=provider_runtime_mode,
            registry=registry,
        )
        # Replace the echo adapter inside the newly created LLMCTL ProviderRegistry
        handle.client.llmctl.registry._providers["echo"] = provider
        return handle

    orig_infra = infra_mod.build_runtime_llm_handle
    orig_profiles = profiles_mod.build_runtime_llm_handle
    orig_factory = factory_mod.build_runtime_llm_handle

    infra_mod.build_runtime_llm_handle = _wrapped_build_handle
    profiles_mod.build_runtime_llm_handle = _wrapped_build_handle
    factory_mod.build_runtime_llm_handle = _wrapped_build_handle
    try:
        yield
    finally:
        infra_mod.build_runtime_llm_handle = orig_infra
        profiles_mod.build_runtime_llm_handle = orig_profiles
        factory_mod.build_runtime_llm_handle = orig_factory


def create_openminion_runtime(
    *,
    runtime_dir: Path,
    provider_name: str = "deterministic",
    model: str | None = None,
    telemetry: SDKTelemetryRecorder | None = None,
) -> APIRuntime:
    """Bootstrap an isolated OpenMinion ``APIRuntime`` with explicit config."""
    started = time.perf_counter()
    runtime_dir.mkdir(parents=True, exist_ok=True)
    effective_provider = "echo" if provider_name == "deterministic" else provider_name
    agent_cfg: dict[str, Any] = {
        "name": "premortem_orchestrator",
        "provider": effective_provider,
    }
    if model:
        agent_cfg["model"] = model
    elif effective_provider == "echo":
        agent_cfg["model"] = "echo"

    config_path = runtime_dir / "agents.json"
    config_path.write_text(
        json.dumps(
            {
                "default_agent": "premortem_orchestrator",
                "agents": {"premortem_orchestrator": agent_cfg},
                "action_policy": {
                    "mode": "auto",
                    "default_action": "require_confirm",
                    "allow_read_only_without_prompt": True,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    data_root = runtime_dir / "data"
    manager = ConfigManager.load(
        str(config_path),
        home_root=runtime_dir,
        data_root=data_root,
    )
    runtime = APIRuntime.from_manager(manager, logging_mode="default")
    if telemetry is not None:
        telemetry.record_runtime_event(
            name="APIRuntime.from_manager",
            status="initialized",
            details={
                "provider_mode": provider_name,
                "effective_provider": effective_provider,
                "init_ms": round((time.perf_counter() - started) * 1000.0, 2),
            },
        )
    return runtime
