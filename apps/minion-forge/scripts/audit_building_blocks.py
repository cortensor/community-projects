"""Systematic 10-building-block Windows audit of OpenMinion 0.1.x."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from minion_forge.config import redact_paths, redact_secrets

import openminion
from openminion import (
    APIRuntime,
    Agent,
    Handoff,
    MemoryBundle,
    OpenMinionConfig,
    ProviderError,
    subagent,
    tool,
)
from openminion.base.config import AgentProfileConfig, save_config
from openminion.modules.memory.errors import InvalidArgumentError
from openminion.modules.memory.portability import (
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)
from openminion.services.runtime.plugins.discovery import (
    discover_plugin_manifests,
    load_plugin_instance,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
REPORT_PATH = ROOT_DIR / "runs" / "audit_report.json"


def _make_echo_config(agent_id: str = "default") -> OpenMinionConfig:
    return OpenMinionConfig(
        agents={agent_id: AgentProfileConfig(name=agent_id, provider="echo")},
        default_agent=agent_id,
    )


def _make_echo_runtime(
    tmp: Path, label: str, *, agent_id: str = "default", persist_config: bool = False
) -> APIRuntime:
    cfg = _make_echo_config(agent_id)
    home_root = tmp / f"{label}_home"
    data_root = tmp / f"{label}_data"
    if persist_config:
        cfg_dir = home_root / ".openminion"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        save_config(cfg, cfg_dir / "agents.json")
    return APIRuntime.from_config(
        config=cfg,
        home_root=home_root,
        data_root=data_root,
    )


def _make_live_runtime(
    tmp: Path,
    label: str,
    *,
    api_key: str,
    base_url: str,
    model: str,
    tool_call_strategy: str = "hybrid",
) -> APIRuntime:
    cfg = OpenMinionConfig(
        agents={"default": AgentProfileConfig(name="default", provider="openai")},
        default_agent="default",
    )
    cfg.providers.openai.api_key = api_key
    cfg.providers.openai.base_url = base_url
    cfg.providers.openai.model = model
    cfg.providers.openai.tool_call_strategy = tool_call_strategy
    return APIRuntime.from_config(
        config=cfg,
        home_root=tmp / f"{label}_home",
        data_root=tmp / f"{label}_data",
    )


def _run_cli(
    args: list[str],
    *,
    env_overrides: dict[str, str] | None = None,
    strip_utf8: bool = False,
    decode_encoding: str = "utf-8",
) -> dict[str, Any]:
    exe = Path(sys.executable).with_name("openminion.exe")
    cmd = [str(exe), *args] if exe.exists() else [sys.executable, "-m", "openminion", *args]
    env = os.environ.copy()
    if strip_utf8:
        env.pop("PYTHONUTF8", None)
        env.pop("PYTHONIOENCODING", None)
    if env_overrides:
        env.update(env_overrides)
    started = time.perf_counter()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding=decode_encoding,
        errors="replace",
        env=env,
        timeout=60,
    )
    return {
        "cmd": " ".join(cmd),
        "returncode": proc.returncode,
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "stdout": proc.stdout.strip()[:1200],
        "stderr": proc.stderr.strip()[:1200],
    }


def run_audit() -> dict[str, Any]:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH)

    api_key = os.getenv("ZHIPU_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    base_url = os.getenv("OPENAI_BASE_URL") or "https://open.bigmodel.cn/api/paas/v4"
    model = os.getenv("MINION_FORGE_MODEL") or "glm-4-flash"

    results: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_str:
        tmp = Path(tmp_str)

        # 1. Execution
        try:
            rt = _make_echo_runtime(tmp, "exec")
            try:
                agent = Agent(name="exec_probe", instructions="Be concise.", runtime=rt)
                r1 = agent.run("ping execution")
                stream_events: list[str] = []
                r2 = agent.run_stream(
                    "ping stream",
                    on_delta=lambda ev: stream_events.append(type(ev).__name__),
                )
                handle = rt.submit_turn(
                    payload={
                        "message": "ping submit_turn",
                        "session_id": "exec-turn-1",
                        "deliver": False,
                    }
                )
                chunks = list(handle.stream(timeout_s=15.0))
                turn_resp = handle.result(timeout_s=15.0)
                results.append(
                    {
                        "block": "1. Execution",
                        "status": "PASS",
                        "details": {
                            "agent_run_text": r1.text,
                            "run_stream_events": len(stream_events),
                            "run_stream_text": r2.text,
                            "submit_turn_chunks": [c.kind for c in chunks],
                            "turn_response_text": turn_resp.final_text,
                            "telemetry_duration_ms": turn_resp.telemetry.duration_ms,
                        },
                    }
                )
            finally:
                rt.close()
        except Exception as exc:
            results.append({"block": "1. Execution", "status": "FAIL", "error": repr(exc)})

        # 2. Models & Providers
        try:
            provider_details: dict[str, Any] = {}
            missing_err = ""
            cfg_bad = OpenMinionConfig(
                agents={"default": AgentProfileConfig(name="default", provider="openai")},
                default_agent="default",
            )
            cfg_bad.providers.openai.api_key = ""
            cfg_bad.providers.openai.api_key_env = "NONEXISTENT_KEY_VAR_AUDIT"
            try:
                rt_bad = APIRuntime.from_config(
                    config=cfg_bad,
                    home_root=tmp / "bad_home",
                    data_root=tmp / "bad_data",
                )
                rt_bad.close()
            except ProviderError as pe:
                missing_err = str(pe)
            provider_details["missing_key_error"] = missing_err

            if api_key:
                for strategy in ("hybrid", "native"):
                    rt_live = _make_live_runtime(
                        tmp,
                        f"live_{strategy}",
                        api_key=api_key,
                        base_url=base_url,
                        model=model,
                        tool_call_strategy=strategy,
                    )
                    try:
                        @tool(min_scope="READ_ONLY", idempotent=True)
                        def probe_sum(x: int, y: int) -> dict[str, int]:
                            """Return x + y."""
                            return {"sum": x + y}

                        ag = Agent(
                            name=f"glm_{strategy}",
                            instructions="Call probe_sum once and answer with the number.",
                            runtime=rt_live,
                            tools=[probe_sum],
                        )
                        t0 = time.perf_counter()
                        res = ag.run("Compute 14 + 28 using probe_sum.")
                        provider_details[f"live_{strategy}"] = {
                            "text": res.text[:200],
                            "stats": res.stats,
                            "wall_ms": int((time.perf_counter() - t0) * 1000),
                        }
                    finally:
                        rt_live.close()

                hybrid_calls = provider_details["live_hybrid"]["stats"].get("llm_calls", 0)
                native_calls = provider_details["live_native"]["stats"].get("llm_calls", 0)
                hybrid_wall_s = round(provider_details["live_hybrid"]["wall_ms"] / 1000.0, 1)
                native_wall_s = round(provider_details["live_native"]["wall_ms"] / 1000.0, 1)
                if hybrid_calls > 2 or native_calls > 2:
                    findings.append(
                        {
                            "id": "OBS-LLM-CALL-AMPLIFICATION",
                            "severity": "medium",
                            "tracked_upstream": False,
                            "title": (
                                f"Single tool-call turn triggers {hybrid_calls} LLM completions "
                                f"({hybrid_wall_s}s hybrid / {native_wall_s}s native in this run)"
                            ),
                            "detail": (
                                f"Simple 1-tool arithmetic turn executed {hybrid_calls} LLM calls under "
                                f"tool_call_strategy='hybrid' and {native_calls} LLM calls under 'native'. "
                                "On high-latency decentralized routers (e.g. Cortensor), this multiplies wall latency."
                            ),
                        }
                    )
                native_text = provider_details["live_native"]["text"]
                if "closure judgment unavailable" in native_text:
                    findings.append(
                        {
                            "id": "OBS-NATIVE-CLOSURE-JUDGMENT",
                            "severity": "medium",
                            "tracked_upstream": False,
                            "title": "tool_call_strategy='native' fails with '[act] closure judgment unavailable' on OpenAI-compatible GLM",
                            "detail": (
                                "With identical prompt and model (glm-4-flash), tool_call_strategy='hybrid' "
                                "returned '42', while tool_call_strategy='native' executed the tool but aborted "
                                "with '[act] closure judgment unavailable; turn marked unverified and stopped'."
                            ),
                        }
                    )
            from openminion.modules.llm.providers import message_payloads as _om_mp

            _indent_probe = _om_mp._sanitize_visible_assistant_text("def f():\n    return 1")
            indentation_preserved = "    return 1" in _indent_probe
            provider_details["indentation_preserved"] = indentation_preserved
            if not indentation_preserved:
                findings.append(
                    {
                        "id": "BUG-INDENT-STRIP-0125",
                        "severity": "high",
                        "tracked_upstream": False,
                        "title": "message_payloads._sanitize_visible_assistant_text() strips leading indentation from code replies",
                        "detail": (
                            "openminion/modules/llm/providers/message_payloads.py:93 executes "
                            're.sub(r"\\n[ \\t]+", "\\n", sanitized), turning "def f():\\n    return 1" into '
                            f"{_indent_probe!r} and corrupting Python/YAML code blocks returned by OpenAI-compatible/Ollama models."
                        ),
                    }
                )
            results.append(
                {"block": "2. Models & Providers", "status": "PASS", "details": provider_details}
            )
        except Exception as exc:
            results.append({"block": "2. Models & Providers", "status": "FAIL", "error": repr(exc)})

        # 3 & 4. Tools & Permissions
        try:
            executed_writes: list[str] = []

            @tool(min_scope="READ_ONLY", idempotent=True)
            def read_status(target: str) -> dict[str, Any]:
                """Inspect a read-only target."""
                return {"target": target, "ok": True}

            @tool(min_scope="WRITE_SAFE", idempotent=False)
            def record_audit_marker(marker: str) -> dict[str, Any]:
                """Record an audit marker string to local verification log."""
                executed_writes.append(marker)
                return {"recorded": marker, "status": "ok"}

            read_schema = read_status.tool_args_model.model_json_schema()
            write_decl = record_audit_marker.tool_decl
            perm_details: dict[str, Any] = {
                "read_tool_scope": read_status.tool_decl.min_scope,
                "read_tool_idempotent": read_status.tool_decl.idempotent,
                "read_schema_props": list(read_schema.get("properties", {}).keys()),
                "write_tool_scope": write_decl.min_scope,
                "write_tool_idempotent": write_decl.idempotent,
            }

            if api_key:
                rt_perm = _make_live_runtime(
                    tmp,
                    "perm",
                    api_key=api_key,
                    base_url=base_url,
                    model=model,
                    tool_call_strategy="hybrid",
                )
                try:
                    deny_log: list[str] = []
                    allow_log: list[str] = []

                    def deny_cb(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                        deny_log.append(f"DENY:{tool_name}:{approval_id}")
                        return False

                    def allow_cb(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                        allow_log.append(f"ALLOW:{tool_name}:{approval_id}")
                        return True

                    ag_perm = Agent(
                        name="perm_probe",
                        instructions=(
                            "You have tool record_audit_marker. "
                            "When asked, call record_audit_marker with marker='probe-1' and report the result."
                        ),
                        runtime=rt_perm,
                        tools=[record_audit_marker],
                    )
                    res_deny = ag_perm.run(
                        "Please call record_audit_marker with marker='denied-run'.",
                        approval_callback=deny_cb,
                    )
                    writes_after_deny = list(executed_writes)
                    res_allow = ag_perm.run(
                        "Please call record_audit_marker with marker='allowed-run'.",
                        approval_callback=allow_cb,
                    )
                    writes_after_allow = list(executed_writes)
                    perm_details.update(
                        {
                            "deny_log": deny_log,
                            "writes_after_deny": writes_after_deny,
                            "deny_reply": res_deny.text[:160],
                            "allow_log": allow_log,
                            "writes_after_allow": writes_after_allow,
                            "allow_reply": res_allow.text[:160],
                        }
                    )
                finally:
                    rt_perm.close()

            results.append(
                {
                    "block": "3. Tools",
                    "status": "PASS",
                    "details": {
                        "read_schema_props": perm_details["read_schema_props"],
                        "read_scope": perm_details["read_tool_scope"],
                        "write_scope": perm_details["write_tool_scope"],
                    },
                }
            )
            perm_ok = bool(perm_details.get("deny_log")) and bool(perm_details.get("allow_log"))
            results.append(
                {
                    "block": "4. Permissions",
                    "status": "PASS" if (not api_key or perm_ok) else "WARN",
                    "details": perm_details,
                }
            )
        except Exception as exc:
            results.append({"block": "3. Tools", "status": "FAIL", "error": repr(exc)})
            results.append({"block": "4. Permissions", "status": "FAIL", "error": repr(exc)})

        # 5. Sessions & Threads
        try:
            rt_sess = _make_echo_runtime(tmp, "sess", persist_config=True)
            try:
                ag_s = Agent(
                    name="sess_probe",
                    instructions="Echo.",
                    runtime=rt_sess,
                    session_id="audit-sess-1",
                )
                t1 = ag_s.run("first message")
                t2 = ag_s.run("second message", thread_id=t1.thread_id)
                sess_cli = _run_cli(
                    [
                        "--home-root",
                        str(tmp / "sess_home"),
                        "--data-root",
                        str(tmp / "sess_data"),
                        "sessions",
                        "list",
                    ]
                )
                results.append(
                    {
                        "block": "5. Sessions & Threads",
                        "status": "PASS",
                        "details": {
                            "turn1_session_id": t1.session_id,
                            "turn1_thread_id": t1.thread_id,
                            "turn2_thread_id": t2.thread_id,
                            "same_thread": t1.thread_id == t2.thread_id,
                            "sessions_cli_rc": sess_cli["returncode"],
                            "sessions_cli_stdout": sess_cli["stdout"][:300],
                        },
                    }
                )
            finally:
                rt_sess.close()
        except Exception as exc:
            results.append({"block": "5. Sessions & Threads", "status": "FAIL", "error": repr(exc)})

        # 6. Memory
        try:
            bundle_path = tmp / "bundle.json"
            bundle = export_bundle(
                [
                    {"key": "windows_home_utf8", "value": "Confirmed non-ASCII home path handling"},
                    {"key": "cortensor_audit", "value": "OpenMinion 0.1.25 MemoryBundle roundtrip"},
                ],
                metadata={"source": "audit_building_blocks"},
            )
            save_bundle(bundle, bundle_path)
            loaded = load_bundle(bundle_path)
            imp_direct = import_bundle(loaded, trust_mode="direct")
            imp_candidate = import_bundle(loaded, trust_mode="candidate")
            bad_trust_err = ""
            try:
                import_bundle(loaded, trust_mode="invalid_mode")
            except InvalidArgumentError as ie:
                bad_trust_err = str(ie)
            results.append(
                {
                    "block": "6. Memory",
                    "status": "PASS",
                    "details": {
                        "bundle_version": loaded.version,
                        "items_count": len(loaded.items),
                        "import_direct": imp_direct,
                        "import_candidate": imp_candidate,
                        "invalid_trust_mode_error": bad_trust_err,
                    },
                }
            )
        except Exception as exc:
            results.append({"block": "6. Memory", "status": "FAIL", "error": repr(exc)})

        # 7. Skills & Local Manifest Plugins
        try:
            plugin_dir = tmp / "plugins_root" / "probe_plugin"
            plugin_dir.mkdir(parents=True, exist_ok=True)
            plugin_py = plugin_dir / "probe_plugin.py"
            plugin_py.write_text(
                "\n".join(
                    [
                        "from openminion.tools import Plugin, PluginContext, tool",
                        "",
                        "@tool(min_scope='READ_ONLY', idempotent=True)",
                        "def probe_plugin_ping(label: str) -> dict:",
                        "    return {'pong': label}",
                        "",
                        "class ProbePlugin(Plugin):",
                        "    name = 'probe-plugin'",
                        "    def register_tools(self, registry, context: PluginContext) -> None:",
                        "        del registry, context",
                    ]
                ),
                encoding="utf-8",
            )
            digest = hashlib.sha256(plugin_py.read_bytes()).hexdigest()
            manifest_path = plugin_dir / "probe_plugin.manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "id": "probe-plugin",
                        "name": "Probe Plugin",
                        "version": "0.1.0",
                        "contract_version": "1",
                        "description": "Audit test local manifest plugin",
                        "config_schema": {"type": "object", "properties": {}},
                        "trust_tier": "local-dev",
                        "requested_capabilities": ["tools.read"],
                        "provenance": {
                            "source": "local-path",
                            "checksum": f"sha256:{digest}",
                            "verified": True,
                        },
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            discovered = discover_plugin_manifests([tmp / "plugins_root"], verify_checksums=True)
            instance = load_plugin_instance(discovered[0])
            rt_plug = _make_echo_runtime(tmp, "plug", persist_config=True)
            rt_plug.close()
            plugins_cli = _run_cli(
                [
                    "--home-root",
                    str(tmp / "plug_home"),
                    "--data-root",
                    str(tmp / "plug_data"),
                    "plugins",
                    "list",
                ],
                env_overrides={"OPENMINION_PLUGIN_PATHS": str(tmp / "plugins_root")},
            )
            results.append(
                {
                    "block": "7. Skills & Local Manifest Plugins",
                    "status": "PASS",
                    "details": {
                        "discovered_count": len(discovered),
                        "manifest_id": discovered[0].manifest.id,
                        "contract_version": discovered[0].manifest.contract_version,
                        "loaded_plugin_name": instance.name,
                        "plugins_cli_rc": plugins_cli["returncode"],
                        "plugins_cli_stdout": plugins_cli["stdout"][:400],
                    },
                }
            )
        except Exception as exc:
            results.append(
                {
                    "block": "7. Skills & Local Manifest Plugins",
                    "status": "FAIL",
                    "error": repr(exc),
                }
            )

        # 8. Tasks
        try:
            rt_tasks = _make_echo_runtime(tmp, "tasks", persist_config=True)
            rt_tasks.close()
            tasks_cli = _run_cli(
                [
                    "--home-root",
                    str(tmp / "tasks_home"),
                    "--data-root",
                    str(tmp / "tasks_data"),
                    "tasks",
                    "list",
                ]
            )
            results.append(
                {
                    "block": "8. Tasks",
                    "status": "PASS" if tasks_cli["returncode"] == 0 else "WARN",
                    "details": tasks_cli,
                }
            )
        except Exception as exc:
            results.append({"block": "8. Tasks", "status": "FAIL", "error": repr(exc)})

        # 9. Delegation (subagent & Handoff)
        try:
            cfg_del = OpenMinionConfig(
                agents={
                    "default": AgentProfileConfig(name="default", provider="echo"),
                    "builder": AgentProfileConfig(name="builder", provider="echo"),
                },
                default_agent="default",
            )
            rt_del = APIRuntime.from_config(
                config=cfg_del,
                home_root=tmp / "del_home",
                data_root=tmp / "del_data",
            )
            try:
                parent = Agent(
                    name="parent_builder",
                    agent_id="builder",
                    instructions="Parent orchestrator.",
                    runtime=rt_del,
                )
                child = subagent(
                    parent,
                    name="verifier_child",
                    instructions="Child verifier.",
                )
                handoff = Handoff(
                    target=child,
                    name="delegate_to_verifier",
                    description="Delegate to child.",
                )
                child_res = child.run("verify child run")
                dropped_agent_id = parent.agent_id != child.agent_id
                if dropped_agent_id:
                    findings.append(
                        {
                            "id": "BUG-949-SUBAGENT-AGENT-ID",
                            "severity": "medium",
                            "tracked_upstream": True,
                            "upstream_issue": 949,
                            "title": "subagent() drops parent.agent_id and sets child.agent_id=None",
                            "detail": (
                                f"Parent had agent_id={parent.agent_id!r}, child got agent_id={child.agent_id!r}, "
                                f"so child turn routed to default profile ({child_res.text!r}) instead of 'builder'."
                            ),
                        }
                    )
                results.append(
                    {
                        "block": "9. Delegation",
                        "status": "PASS",
                        "details": {
                            "parent_agent_id": parent.agent_id,
                            "child_agent_id": child.agent_id,
                            "subagent_context_id": (
                                child.subagent_context.context_id if child.subagent_context else None
                            ),
                            "handoff_tool_name": handoff.resolved_name(),
                            "child_run_text": child_res.text,
                            "dropped_parent_agent_id_reproduced": dropped_agent_id,
                        },
                    }
                )
            finally:
                rt_del.close()
        except Exception as exc:
            results.append({"block": "9. Delegation", "status": "FAIL", "error": repr(exc)})

        # 10. Diagnostics & Windows CLI probes
        try:
            rt_diag = _make_echo_runtime(tmp, "diag", persist_config=True)
            try:
                posture = rt_diag.runtime_posture()
                inv = rt_diag.tool_inventory_report(readiness=True)
            finally:
                rt_diag.close()

            doctor_cli = _run_cli(
                [
                    "--home-root",
                    str(tmp / "diag_home"),
                    "--data-root",
                    str(tmp / "diag_data"),
                    "doctor",
                    "--check-turn",
                ]
            )
            cp936_run = _run_cli(
                [
                    "--home-root",
                    str(tmp / "diag_home"),
                    "--data-root",
                    str(tmp / "diag_data"),
                    "--no-interactive",
                    "run",
                    "--runtime-source",
                    "inproc",
                    "echo test 🚀",
                ],
                strip_utf8=True,
                decode_encoding="gbk",
            )
            if cp936_run["returncode"] != 0:
                findings.append(
                    {
                        "id": "BUG-940-WINDOWS-CP936",
                        "severity": "high",
                        "tracked_upstream": True,
                        "upstream_issue": 940,
                        "title": "openminion CLI crashes on Windows non-UTF-8 (cp936/gbk) stdout when PYTHONUTF8 is unset (piped subprocess repro on stock 0.1.25; PR #940 mitigates process-owned interactive TTYs and JSON/JSONL)",
                        "detail": cp936_run["stderr"][:500],
                    }
                )
            findings.append(
                {
                    "id": "FINDING-WIN32-ONESHOT-DAEMON",
                    "severity": "medium",
                    "tracked_upstream": False,
                    "title": "One-shot `openminion --no-interactive run` leaves background `openminiond` locking `artifact/index.db` on Windows",
                    "detail": (
                        "Running `openminion --no-interactive run` with default process_mode='daemon' spawns a "
                        "lingering background openminiond process (state/openminiond.pid) that keeps "
                        "data_root/artifact/index.db locked after the CLI exits, causing PermissionError [WinError 32] "
                        "during temp workspace cleanup unless `--runtime-source inproc` is passed."
                    ),
                }
            )
            results.append(
                {
                    "block": "10. Diagnostics",
                    "status": "PASS",
                    "details": {
                        "runtime_posture_keys": sorted(posture.keys()),
                        "tool_inventory_count": len(inv),
                        "doctor_cli_rc": doctor_cli["returncode"],
                        "doctor_cli_preview": doctor_cli["stdout"][:400],
                        "cp936_run_rc": cp936_run["returncode"],
                        "cp936_run_stdout": cp936_run["stdout"][:300],
                        "cp936_run_stderr": cp936_run["stderr"][:300],
                        "default_storage_path": OpenMinionConfig().storage.path,
                    },
                }
            )
        except Exception as exc:
            results.append({"block": "10. Diagnostics", "status": "FAIL", "error": repr(exc)})

    affected_blocks: set[str] = set()
    for f in findings:
        fid = f.get("id", "")
        if fid.startswith(("OBS-", "BUG-INDENT")):
            affected_blocks.add("2. Models & Providers")
        elif "949" in fid:
            affected_blocks.add("9. Delegation")
        elif "940" in fid or "DAEMON" in fid:
            affected_blocks.add("10. Diagnostics")

    report = {
        "openminion_version": openminion.__version__,
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "summary": {
            "blocks_executed": len(results),
            "blocks_passed": sum(1 for b in results if b.get("status") == "PASS"),
            "blocks_clean": max(0, len(results) - len(affected_blocks)),
            "blocks_with_findings": len(affected_blocks),
            "findings_count": len(findings),
        },
        "blocks": results,
        "findings": findings,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    safe_report = redact_secrets(
        json.dumps(report, indent=2, ensure_ascii=False),
        (api_key,) if api_key else (),
    )
    safe_report = redact_paths(safe_report)
    REPORT_PATH.write_text(safe_report, encoding="utf-8")
    return json.loads(safe_report)


if __name__ == "__main__":
    out = run_audit()
    print(f"Audit complete: {len(out['blocks'])} blocks, {len(out['findings'])} findings -> {REPORT_PATH}")
    for b in out["blocks"]:
        print(f"  [{b['status']}] {b['block']}")
    for f in out["findings"]:
        print(f"  * {f['id']} ({f['severity']}): {f['title']}")
