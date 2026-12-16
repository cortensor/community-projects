"""Read-only diagnostic inspector for OpenMinion 0.1 projects."""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

from minionprobe.models import (
    ConfigFinding,
    DatabaseHealth,
    EnvironmentInfo,
    ProjectDiagnosticReport,
    TraceSummary,
)

VALID_ACTION_POLICY_MODES = {"ask", "auto", "bypass"}
KNOWN_PROVIDERS = {
    "openai",
    "anthropic",
    "openrouter",
    "cerebras",
    "groq",
    "ollama",
    "cortensor",
    "echo",
}


def inspect_environment() -> EnvironmentInfo:
    """Inspect active Python runtime and installed openminion SDK version."""
    py_ver = sys.version.split()[0]
    py_mm = f"{sys.version_info.major}.{sys.version_info.minor}"
    try:
        import openminion

        sdk_ver = str(getattr(openminion, "__version__", "unknown"))
    except Exception as exc:  # pragma: no cover
        sdk_ver = f"unavailable ({exc})"

    notes: list[str] = []
    if sys.version_info < (3, 11):
        notes.append("OpenMinion 0.1 requires Python >= 3.11.")
    elif sys.version_info >= (3, 14):
        notes.append(
            "Python 3.14+ detected: PEP 649 deferred annotations can trigger NameError in "
            "@openminion.tool when functions have TYPE_CHECKING-only return/variadic annotations "
            "without `from __future__ import annotations`."
        )
    else:
        notes.append(f"Python {py_ver} is within the verified OpenMinion 0.1 support window.")

    return EnvironmentInfo(
        python_version=py_ver,
        python_major_minor=py_mm,
        openminion_version=sdk_ver,
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        notes=notes,
    )


def find_config_path(target_root: Path) -> Path | None:
    """Locate an OpenMinion agents.json file within target_root."""
    candidates = [
        target_root / ".openminion" / "agents.json",
        target_root / "agents.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate if candidate.resolve() == candidate.absolute() else None
    return None


def inspect_config_file(
    config_path: Path,
    *,
    content: bytes | None = None,
) -> tuple[bool, str, str, list[ConfigFinding], list[dict[str, Any]]]:
    """Validate an OpenMinion agents.json file without modifying anything."""
    findings: list[ConfigFinding] = []
    suggested_patches: list[dict[str, Any]] = []
    active_provider = ""
    action_policy_mode = ""

    if not config_path.exists():
        findings.append(
            ConfigFinding(
                code="CONFIG_MISSING",
                severity="error",
                message=f"No OpenMinion config found at {config_path}.",
                field_path="agents.json",
                recommendation="Run `openminion config init` or create `.openminion/agents.json`.",
            )
        )
        return False, active_provider, action_policy_mode, findings, suggested_patches

    try:
        raw = json.loads((content if content is not None else config_path.read_bytes()).decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        findings.append(
            ConfigFinding(
                code="CONFIG_INVALID_JSON",
                severity="error",
                message=f"agents.json is not valid JSON: {exc}",
                field_path="agents.json",
                recommendation="Fix JSON syntax before initializing APIRuntime.",
            )
        )
        return False, active_provider, action_policy_mode, findings, suggested_patches

    if not isinstance(raw, dict):
        findings.append(
            ConfigFinding(
                code="CONFIG_NOT_OBJECT",
                severity="error",
                message="agents.json top-level payload must be a JSON object.",
                field_path="$",
                recommendation="Replace top-level JSON with an OpenMinion config object.",
            )
        )
        return False, active_provider, action_policy_mode, findings, suggested_patches

    config_valid = True
    selected = None
    parsed = None
    try:
        from openminion.base.config import OpenMinionConfig, resolve_default_agent_id

        parsed = OpenMinionConfig.from_dict(raw)
        if raw.get("agents"):
            selected = resolve_default_agent_id(parsed)
    except Exception as exc:
        config_valid = False
        findings.append(
            ConfigFinding(
                code="CONFIG_SCHEMA_ERROR",
                severity="error",
                message=f"SDK rejected config or default_agent ({type(exc).__name__}).",
                field_path="$",
                recommendation="Align field names and types with OpenMinion 0.1 schema.",
            )
        )

    # Check agents block
    agents = raw.get("agents")
    if not isinstance(agents, dict) or not agents:
        config_valid = False
        findings.append(
            ConfigFinding(
                code="AGENTS_EMPTY",
                severity="error",
                message="No agent profiles configured under `agents`.",
                field_path="agents",
                recommendation="Define at least one agent profile (e.g., `openminion`).",
            )
        )
    else:
        selected_agent = agents.get(selected)
        if isinstance(selected_agent, dict):
            active_provider = str(selected_agent.get("provider") or "").strip().lower()
            if not active_provider:
                findings.append(
                    ConfigFinding(
                        code="AGENT_PROVIDER_MISSING",
                        severity="error",
                        message="Default agent profile does not specify a `provider`.",
                        field_path="agents.*.provider",
                        recommendation="Set `provider` to openai, ollama, cortensor, or echo.",
                    )
                )
                config_valid = False
            elif active_provider not in KNOWN_PROVIDERS:
                findings.append(
                    ConfigFinding(
                        code="AGENT_PROVIDER_UNKNOWN",
                        severity="error",
                        message=f"Unknown provider {active_provider!r} configured on default agent.",
                        field_path="agents.*.provider",
                        recommendation=f"Use one of: {', '.join(sorted(KNOWN_PROVIDERS))}.",
                    )
                )
                config_valid = False

    # Check action policy safety
    action_policy = raw.get("action_policy")
    if not isinstance(action_policy, dict):
        findings.append(
            ConfigFinding(
                code="ACTION_POLICY_MISSING",
                severity="warning",
                message="Missing `action_policy` block; runtime defaults will be used.",
                field_path="action_policy",
                recommendation="Explicitly configure `action_policy.mode` (`ask` or `auto`).",
            )
        )
        suggested_patches.append(
            {
                "id": "fix-action-policy",
                "field": "action_policy.mode",
                "summary": "Set explicit safe action_policy (`mode=ask`, `allow_read_only_without_prompt=true`).",
                "patch": {
                    "action_policy": {
                        "mode": "ask",
                        "default_action": "require_confirm",
                        "allow_read_only_without_prompt": True,
                    }
                },
            }
        )
    else:
        action_policy_mode = str(action_policy.get("mode") or "").strip().lower()
        mode = action_policy.get("mode")
        if mode is None or isinstance(mode, str) and not mode.strip():
            action_policy_mode = "auto"
        if action_policy_mode not in VALID_ACTION_POLICY_MODES:
            config_valid = False
            findings.append(
                ConfigFinding(
                    code="ACTION_POLICY_INVALID_MODE",
                    severity="error",
                    message=(
                        f"Invalid `action_policy.mode`={action_policy_mode!r}; "
                        f"expected {sorted(VALID_ACTION_POLICY_MODES)}. "
                        + (
                            "SDK 0.1.27 defaults unknown strings to auto."
                            if isinstance(mode, str)
                            else "Use a string."
                        )
                    ),
                    field_path="action_policy.mode",
                    recommendation="Set `action_policy.mode` to `ask` or `auto`.",
                )
            )
            suggested_patches.append(
                {
                    "id": "fix-action-policy-mode",
                    "field": "action_policy.mode",
                    "summary": "Repair invalid `action_policy.mode` -> `ask`.",
                    "patch": {"action_policy": {"mode": "ask"}},
                }
            )
        elif action_policy_mode == "bypass":
            findings.append(
                ConfigFinding(
                    code="ACTION_POLICY_BYPASSED",
                    severity="warning",
                    message=(
                        f"`action_policy.mode` is {action_policy_mode!r}: write and destructive "
                        "tools will execute WITHOUT human confirmation!"
                    ),
                    field_path="action_policy.mode",
                    recommendation="Switch `action_policy.mode` to `ask` or `auto` for guarded writes.",
                )
            )
            suggested_patches.append(
                {
                    "id": "harden-action-policy",
                    "field": "action_policy.mode",
                    "summary": "Harden `action_policy.mode` from bypass to `ask`.",
                    "patch": {
                        "action_policy": {
                            "mode": "ask",
                            "default_action": "require_confirm",
                            "allow_read_only_without_prompt": True,
                        }
                    },
                }
            )

    # Check gateway timeouts
    gateway = raw.get("gateway", {})
    if isinstance(gateway, dict):
        turn_timeout = gateway.get("api_turn_timeout_seconds")
        if isinstance(turn_timeout, (int, float)) and turn_timeout < 5:
            findings.append(
                ConfigFinding(
                    code="GATEWAY_TIMEOUT_TOO_LOW",
                    severity="warning",
                    message=f"`gateway.api_turn_timeout_seconds` is {turn_timeout}s (< 5s), which can abort multi-step tool calls.",
                    field_path="gateway.api_turn_timeout_seconds",
                    recommendation="Increase `gateway.api_turn_timeout_seconds` to at least 45.",
                )
            )
            suggested_patches.append(
                {
                    "id": "fix-gateway-timeout",
                    "field": "gateway.api_turn_timeout_seconds",
                    "summary": "Raise `gateway.api_turn_timeout_seconds` from low value to 45s.",
                    "patch": {"gateway": {"api_turn_timeout_seconds": 45}},
                }
            )

    # Check runtime demo_mode mismatch & daemon_auto_start
    runtime_cfg = raw.get("runtime", {})
    if isinstance(runtime_cfg, dict):
        if runtime_cfg.get("demo_mode") is True and active_provider not in {"", "echo"}:
            findings.append(
                ConfigFinding(
                    code="RUNTIME_DEMO_MODE_MISMATCH",
                    severity="warning",
                    message=(
                        f"`runtime.demo_mode` is true while active provider is {active_provider!r}. "
                        "This can mask real provider setup issues."
                    ),
                    field_path="runtime.demo_mode",
                    recommendation="Set `runtime.demo_mode` to `false` when using a live provider.",
                )
            )
            suggested_patches.append(
                {
                    "id": "disable-demo-mode",
                    "field": "runtime.demo_mode",
                    "summary": "Set `runtime.demo_mode` to false for real-provider execution.",
                    "patch": {"runtime": {"demo_mode": False}},
                }
            )

    # Check providers block for hardcoded secrets & Cortensor-specific readiness
    providers = raw.get("providers", {})
    if isinstance(providers, dict):
        for pname, pcfg in providers.items():
            if not isinstance(pcfg, dict):
                continue
            inline_key = str(pcfg.get("api_key") or "").strip()
            if inline_key and not inline_key.startswith("${"):
                findings.append(
                    ConfigFinding(
                        code="HARDCODED_API_KEY",
                        severity="warning",
                        message=f"Provider `{pname}` has a literal `api_key` stored in agents.json.",
                        field_path=f"providers.{pname}.api_key",
                        recommendation=f"Clear `providers.{pname}.api_key` and supply via env var `{pcfg.get('api_key_env', pname.upper() + '_API_KEY')}`.",
                    )
                )
                suggested_patches.append(
                    {
                        "id": f"clear-inline-key-{pname}",
                        "field": f"providers.{pname}.api_key",
                        "summary": f"Remove inline API key from `providers.{pname}.api_key` so env var is used.",
                        "patch": {"providers": {pname: {"api_key": ""}}},
                    }
                )

        if active_provider == "cortensor":
            ccfg = providers.get("cortensor", {})
            if isinstance(ccfg, dict):
                from openminion.base.config.providers import CortensorProviderConfig

                effective = parsed.providers.cortensor if parsed else CortensorProviderConfig()
                base_url = str(ccfg.get("base_url", effective.base_url))
                timeout_s = (
                    effective.timeout_seconds
                    if parsed
                    else ccfg.get("timeout_seconds", effective.timeout_seconds)
                )
                precommit_s = (
                    effective.precommit_timeout_seconds
                    if parsed
                    else ccfg.get("precommit_timeout_seconds", effective.precommit_timeout_seconds)
                )
                margin = max(effective.transport_timeout_buffer_seconds, 60)
                if not base_url.startswith(("http://", "https://")):
                    findings.append(
                        ConfigFinding(
                            code="CORTENSOR_INVALID_BASE_URL",
                            severity="error",
                            message="Cortensor `base_url` must be an http(s) URL.",
                            field_path="providers.cortensor.base_url",
                            recommendation="Set `providers.cortensor.base_url` to your Cortensor Router/Portal `/api/v2/completions` endpoint.",
                        )
                    )
                    config_valid = False
                if isinstance(timeout_s, (int, float)) and isinstance(precommit_s, (int, float)):
                    if timeout_s < precommit_s + margin:
                        findings.append(
                            ConfigFinding(
                                code="CORTENSOR_TIMEOUT_MISMATCH",
                                severity="warning",
                                message=(
                                    f"Cortensor `timeout_seconds` ({timeout_s}s) leaves insufficient headroom over "
                                    f"`precommit_timeout_seconds` ({precommit_s}s)."
                                ),
                                field_path="providers.cortensor.timeout_seconds",
                                recommendation=f"Allow at least {precommit_s + margin}s for the completion payload.",
                            )
                        )

    # Check storage path
    storage = raw.get("storage", {})
    if isinstance(storage, dict):
        storage_path = str(storage.get("path") or "").strip()
        if storage_path:
            sp = Path(storage_path)
            if sp.is_absolute() and not sp.parent.exists():
                findings.append(
                    ConfigFinding(
                        code="STORAGE_PARENT_MISSING",
                        severity="warning",
                        message=f"Configured `storage.path` parent directory does not exist: {sp.parent}",
                        field_path="storage.path",
                        recommendation="Use a local relative path or ensure the `.openminion/state` directory exists.",
                    )
                )

    return config_valid, active_provider, action_policy_mode, findings, suggested_patches


def inspect_sqlite_database(db_path: Path, display_name: str) -> DatabaseHealth:
    """Only open a private, stable copy. Skip uncheckpointed or changing sources."""

    def skipped(reason: str) -> DatabaseHealth:
        return DatabaseHealth(
            name=display_name,
            path=str(db_path),
            size_bytes=0,
            integrity_ok=False,
            skipped=True,
            integrity_detail=reason,
        )

    def state():
        if db_path.resolve() != db_path.absolute():
            raise ValueError("symlink")
        for suffix in ("-wal", "-journal"):
            sidecar = Path(str(db_path) + suffix)
            if sidecar.is_symlink() or (sidecar.exists() and sidecar.stat().st_size):
                raise ValueError("pending WAL or journal")
        st = db_path.stat()
        return st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    try:
        before = state()
        with tempfile.TemporaryDirectory(prefix="probe-db-") as temp:
            snapshot = Path(temp) / "snapshot.db"
            shutil.copyfile(db_path, snapshot)
            if before != state():
                return skipped("source changed during snapshot")
            return _inspect_snapshot(snapshot, db_path, display_name)
    except (ValueError, OSError) as exc:
        return skipped(str(exc) if isinstance(exc, ValueError) else type(exc).__name__)


def _inspect_snapshot(snapshot: Path, db_path: Path, display_name: str) -> DatabaseHealth:
    size_bytes = snapshot.stat().st_size
    if size_bytes == 0:
        return DatabaseHealth(
            name=display_name,
            path=str(db_path),
            size_bytes=0,
            integrity_ok=False,
            integrity_detail="empty file (0 bytes)",
            error="SQLite file is empty",
        )

    uri = snapshot.resolve().as_uri() + "?mode=ro"
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=2.0)
        cur = conn.cursor()
        integrity_rows = cur.execute("PRAGMA integrity_check;").fetchall()
        integrity_values = [str(row[0]) for row in integrity_rows]
        integrity_ok = integrity_values == ["ok"]
        journal_row = cur.execute("PRAGMA journal_mode;").fetchone()
        journal_mode = str(journal_row[0]) if journal_row else ""

        tables: dict[str, int] = {}
        table_rows = cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        for (table_name,) in table_rows:
            try:
                quoted_name = '"' + str(table_name).replace('"', '""') + '"'
                count_row = cur.execute(f"SELECT COUNT(*) FROM {quoted_name};").fetchone()
                tables[str(table_name)] = int(count_row[0]) if count_row else 0
            except sqlite3.Error:
                tables[str(table_name)] = -1

        return DatabaseHealth(
            name=display_name,
            path=str(db_path),
            size_bytes=size_bytes,
            integrity_ok=integrity_ok,
            integrity_detail="; ".join(integrity_values),
            journal_mode=journal_mode,
            tables=tables,
        )
    except sqlite3.Error as exc:
        return DatabaseHealth(
            name=display_name,
            path=str(db_path),
            size_bytes=size_bytes,
            integrity_ok=False,
            integrity_detail="error",
            error=str(exc),
        )
    finally:
        if conn is not None:
            conn.close()


def inspect_project_databases(target_root: Path) -> list[DatabaseHealth]:
    """Discover and inspect all SQLite databases inside an OpenMinion project."""
    data_root = target_root / ".openminion"
    search_root = data_root if data_root.is_dir() else target_root
    if search_root.is_symlink():
        return []
    db_files: list[Path] = []
    for suffix in ("*.db", "*.sqlite", "*.sqlite3"):
        for path in sorted(search_root.rglob(suffix)):
            if ".bak" in path.parts or ".venv" in path.parts or ".git" in path.parts:
                continue
            db_files.append(path)

    results: list[DatabaseHealth] = []
    for db_path in sorted(set(db_files)):
        try:
            rel = db_path.relative_to(search_root).as_posix()
        except ValueError:
            rel = db_path.name
        results.append(inspect_sqlite_database(db_path, rel))
    return results


def inspect_project_traces(target_root: Path) -> TraceSummary:
    """Scan JSONL run trace files under the target project or reports directory."""
    trace_files: list[Path] = []
    for path in sorted(target_root.rglob("*.jsonl")):
        if ".venv" in path.parts or ".git" in path.parts:
            continue
        trace_files.append(path)

    total_events = 0
    malformed_lines = 0
    error_events = 0
    checked = errors = 0
    for trace_file in trace_files[:50]:
        if trace_file.is_symlink() or not trace_file.is_file():
            continue
        try:
            with trace_file.open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        malformed_lines += 1
                        continue
                    total_events += 1
                    if isinstance(obj, dict):
                        event = str(obj.get("event_type") or obj.get("level") or "").lower()
                        if "error" in event or obj.get("error") or obj.get("error_type"):
                            error_events += 1
            checked += 1
        except OSError:
            errors += 1

    return TraceSummary(
        files_checked=checked,
        files_skipped=len(trace_files) - checked - errors,
        read_errors=errors,
        files_found=len(trace_files),
        total_events=total_events,
        malformed_lines=malformed_lines,
        error_events=error_events,
        sample_files=[str(p.relative_to(target_root)) for p in trace_files[:10]],
    )


def inspect_openminion_project(target_root: str | Path) -> ProjectDiagnosticReport:
    """Run a complete read-only diagnostic audit of an OpenMinion 0.1 project."""
    root = Path(target_root).expanduser().resolve()
    env_info = inspect_environment()
    config_path = find_config_path(root)

    digest = None
    if config_path is None:
        config_valid = False
        active_provider = ""
        action_policy_mode = ""
        findings = [
            ConfigFinding(
                code="CONFIG_MISSING",
                severity="error",
                message=f"No `.openminion/agents.json` or `agents.json` found under {root}.",
                field_path=".openminion/agents.json",
                recommendation="Initialize with `openminion --home-root <dir> config init`.",
            )
        ]
        suggested_patches: list[dict[str, Any]] = []
    else:
        try:
            content = config_path.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
        except OSError:
            content = b""
        (
            config_valid,
            active_provider,
            action_policy_mode,
            findings,
            suggested_patches,
        ) = inspect_config_file(config_path, content=content)

    databases = inspect_project_databases(root)
    for db in databases:
        if db.skipped or -1 in db.tables.values():
            findings.append(
                ConfigFinding(
                    code="SQLITE_INCOMPLETE",
                    severity="warning",
                    message=f"{db.name}: {db.integrity_detail if db.skipped else 'table count unavailable'}",
                )
            )
        if not db.skipped and not db.integrity_ok:
            findings.append(
                ConfigFinding(
                    code="SQLITE_INTEGRITY_FAILED",
                    severity="error",
                    message=f"SQLite DB `{db.name}` failed integrity check: {db.error or db.integrity_detail}",
                    field_path=db.name,
                    recommendation="Restore from `.bak` backup or reinitialize state DB.",
                )
            )

    traces = inspect_project_traces(root)
    if traces.read_errors or traces.files_skipped:
        findings.append(
            ConfigFinding(
                code="TRACE_INCOMPLETE",
                severity="warning",
                message=f"Trace errors: {traces.read_errors}, skipped: {traces.files_skipped}",
            )
        )
    if traces.malformed_lines > 0:
        findings.append(
            ConfigFinding(
                code="TRACE_MALFORMED_JSONL",
                severity="warning",
                message=f"Found {traces.malformed_lines} malformed JSONL line(s) across {traces.files_found} trace file(s).",
                field_path="*.jsonl",
                recommendation="Check writers for partial flushes or interrupted turns.",
            )
        )

    has_error = any(f.severity == "error" for f in findings)
    has_warning = any(f.severity == "warning" for f in findings)
    overall_status = "broken" if has_error else ("degraded" if has_warning else "healthy")

    return ProjectDiagnosticReport(
        target_root=str(root),
        config_sha256=digest,
        config_path=str(config_path) if config_path else None,
        config_valid=config_valid,
        active_provider=active_provider,
        action_policy_mode=action_policy_mode,
        environment=env_info,
        findings=findings,
        databases=databases,
        traces=traces,
        overall_status=overall_status,
        suggested_patches=suggested_patches,
    )
