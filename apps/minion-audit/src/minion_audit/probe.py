"""Automated OpenMinion 0.1.x building-block & bug-reproduction probe."""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
from pathlib import Path

import openminion
from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    Handoff,
    MemoryBundle,
    ProviderError,
    subagent,
    tool,
)
from pydantic import BaseModel

from minion_audit.configs import write_portable_config
from minion_audit.models import ProbeCheck, ProbeReport


class _SampleSchema(BaseModel):
    decision: str
    reason: str


def run_sdk_probe(*, include_runtime_boot: bool = True) -> ProbeReport:
    """Exercise OpenMinion 0.1.x building blocks and verify reproducible SDK findings."""
    checks: list[ProbeCheck] = []

    # 1. @tool decorator metadata & READ_ONLY classification
    @tool(min_scope="READ_ONLY", idempotent=True)
    def sample_read_tool(item_id: str) -> str:
        """Read-only probe tool."""
        return f"item:{item_id}"

    decl = sample_read_tool.tool_decl
    checks.append(
        ProbeCheck(
            check_id="BB-01",
            building_block="@tool decorator (READ_ONLY + idempotent)",
            status="PASS" if decl.min_scope == "READ_ONLY" and decl.idempotent else "ERROR",
            detail=f"name={decl.name}, min_scope={decl.min_scope}, idempotent={decl.idempotent}",
            reference="openminion.tools.decorator",
        )
    )

    # 2. Bug #1a: Handoff.resolved_description() IndexError on whitespace-only instructions
    ws_peer = Agent(name="ws_peer", instructions="   \n  ")
    try:
        desc = Handoff(target=ws_peer).resolved_description()
        checks.append(
            ProbeCheck(
                check_id="BUG-01A",
                building_block="Handoff.resolved_description (whitespace instructions)",
                status="PASS",
                detail=f"Handled gracefully -> {desc!r}",
                reference="openminion.api.handoff.Handoff.resolved_description",
            )
        )
    except IndexError as exc:
        checks.append(
            ProbeCheck(
                check_id="BUG-01A",
                building_block="Handoff.resolved_description (whitespace instructions)",
                status="BUG_REPRODUCED",
                detail=f"Raises IndexError: {exc} when target.instructions is whitespace-only",
                reference="patches/0001-fix-handoff-whitespace-resolution.patch",
            )
        )

    # 3. Bug #1b: Handoff.resolved_description/name with whitespace overrides
    ws_desc = Handoff(
        target=Agent(name="peer", instructions="Valid instructions"),
        description="   ",
    ).resolved_description()
    ws_name = Handoff(target=Agent(name="peer"), name="   ").resolved_name()
    if ws_desc == "" or ws_name == "":
        checks.append(
            ProbeCheck(
                check_id="BUG-01B",
                building_block="Handoff.resolved_name / resolved_description (whitespace override)",
                status="BUG_REPRODUCED",
                detail=f"Whitespace overrides return empty strings: name={ws_name!r}, description={ws_desc!r}",
                reference="patches/0001-fix-handoff-whitespace-resolution.patch",
            )
        )
    else:
        checks.append(
            ProbeCheck(
                check_id="BUG-01B",
                building_block="Handoff.resolved_name / resolved_description (whitespace override)",
                status="PASS",
                detail=f"Resolved cleanly: name={ws_name!r}, description={ws_desc!r}",
                reference="openminion.api.handoff",
            )
        )

    # 4. Bug #2: Agent._coerce_output stops at first unrelated JSON object in prose
    structured_agent = Agent(output_type=_SampleSchema)
    prose_with_two_json = (
        'Observed metadata {"status": "ok"} from tool. '
        'Final verdict: {"decision": "approve", "reason": "all checks passed"}'
    )
    try:
        parsed = structured_agent._coerce_output(prose_with_two_json)
        checks.append(
            ProbeCheck(
                check_id="BUG-02",
                building_block="Agent._coerce_output (multi-JSON prose recovery)",
                status="PASS",
                detail=f"Recovered schema-valid object: {parsed}",
                reference="openminion.api.agent._extract_json_object",
            )
        )
    except AgentOutputValidationError:
        checks.append(
            ProbeCheck(
                check_id="BUG-02",
                building_block="Agent._coerce_output (multi-JSON prose recovery)",
                status="BUG_REPRODUCED",
                detail="Fails with AgentOutputValidationError because _extract_json_object returns only the first {...} span",
                reference="patches/0002-fix-agent-json-object-recovery.patch",
            )
        )

    # 5. MemoryBundle round-trip serialization
    bundle = MemoryBundle(
        items=[{"rule_id": "OM001", "severity": "HIGH"}],
        metadata={"probe": True},
    )
    restored = MemoryBundle.from_json(bundle.to_json())
    checks.append(
        ProbeCheck(
            check_id="BB-02",
            building_block="MemoryBundle portable JSON round-trip",
            status="PASS" if restored.items == bundle.items and restored.metadata == bundle.metadata else "ERROR",
            detail=f"version={restored.version}, items={len(restored.items)}",
            reference="openminion.modules.memory.portability.MemoryBundle",
        )
    )

    if include_runtime_boot:
        with tempfile.TemporaryDirectory(prefix="om_probe_") as tmp:
            root = Path(tmp)
            prev_home = os.environ.get("OPENMINION_HOME")
            prev_data = os.environ.get("OPENMINION_DATA_ROOT")
            os.environ["OPENMINION_HOME"] = str(root / "home")
            os.environ["OPENMINION_DATA_ROOT"] = str(root / "data")
            try:
                # 6. Setup preset ID ("cortensor-portal") rejected in agents.json runtime provider
                bad_cfg = root / "preset.agents.json"
                bad_cfg.write_text(
                    json.dumps(
                        {
                            "default_agent": "default",
                            "agents": {"default": {"provider": "cortensor-portal"}},
                        }
                    ),
                    encoding="utf-8",
                )
                try:
                    rt_bad = APIRuntime.from_config_path(str(bad_cfg), logging_mode="interactive")
                    rt_bad.close()
                    checks.append(
                        ProbeCheck(
                            check_id="DX-01",
                            building_block="APIRuntime provider preset alignment",
                            status="PASS",
                            detail="cortensor-portal accepted directly in agents.json",
                            reference="openminion.modules.llm.providers.factory",
                        )
                    )
                except ProviderError as exc:
                    checks.append(
                        ProbeCheck(
                            check_id="DX-01",
                            building_block="APIRuntime provider preset alignment",
                            status="WARN",
                            detail=f"Setup preset 'cortensor-portal' rejected by APIRuntime: {exc}",
                            reference="openminion.modules.llm.providers.factory",
                        )
                    )

                # 7. Echo APIRuntime bootstrap, posture diagnostics, and subagent agent_id propagation
                echo_cfg = write_portable_config(
                    root / "echo.agents.json",
                    "echo",
                    agent_id="custom-auditor",
                    storage_path=str(root / "state" / "openminion.db"),
                )
                runtime = APIRuntime.from_config_path(str(echo_cfg), logging_mode="interactive")
                try:
                    posture = runtime.runtime_posture(agent_id="custom-auditor")
                    inv = runtime.tool_inventory_report()
                    checks.append(
                        ProbeCheck(
                            check_id="BB-03",
                            building_block="APIRuntime diagnostics (runtime_posture + tool_inventory_report)",
                            status="PASS" if isinstance(posture, dict) and isinstance(inv, list) else "ERROR",
                            detail=f"posture_keys={len(posture)}, built_in_tools_registered={len(inv)}",
                            reference="openminion.api.runtime.APIRuntime",
                        )
                    )

                    # Known upstream issue #949 verification: subagent() drops parent.agent_id
                    with Agent(runtime=runtime, agent_id="custom-auditor", name="parent") as parent:
                        child = subagent(parent, name="child", timeout_seconds=30)
                        if child.agent_id != parent.agent_id:
                            checks.append(
                                ProbeCheck(
                                    check_id="KNOWN-949",
                                    building_block="subagent() parent.agent_id propagation",
                                    status="BUG_REPRODUCED",
                                    detail=(
                                        f"parent.agent_id={parent.agent_id!r} dropped -> "
                                        f"child.agent_id={child.agent_id!r} (upstream issue #949)"
                                    ),
                                    reference="https://github.com/openminion/openminion/issues/949",
                                )
                            )
                        else:
                            checks.append(
                                ProbeCheck(
                                    check_id="KNOWN-949",
                                    building_block="subagent() parent.agent_id propagation",
                                    status="PASS",
                                    detail=f"child inherited agent_id={child.agent_id!r}",
                                    reference="openminion.api.handoff.subagent",
                                )
                            )

                        echo_res = parent.run("health check")
                        checks.append(
                            ProbeCheck(
                                check_id="BB-04",
                                building_block="Agent.run (echo provider + session persistence)",
                                status="PASS" if echo_res.session_id else "ERROR",
                                detail=f"run_state={echo_res.run_state}, session_id={echo_res.session_id}",
                                reference="openminion.api.agent.Agent.run",
                            )
                        )
                finally:
                    runtime.close()
            finally:
                if prev_home is None:
                    os.environ.pop("OPENMINION_HOME", None)
                else:
                    os.environ["OPENMINION_HOME"] = prev_home
                if prev_data is None:
                    os.environ.pop("OPENMINION_DATA_ROOT", None)
                else:
                    os.environ["OPENMINION_DATA_ROOT"] = prev_data

    return ProbeReport(
        openminion_version=str(openminion.__version__),
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        platform=f"{platform.system()} {platform.release()}",
        checks=checks,
    )
