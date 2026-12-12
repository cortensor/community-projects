"""Deterministic AST, JSON, and pyproject scanner for OpenMinion & Cortensor repos."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from minion_audit.models import AuditFinding, ScanReport

VALID_MIN_SCOPES = frozenset({"READ_ONLY", "WRITE_SAFE", "POWER_USER", "UI_AUTOMATION"})
RUNTIME_PROVIDER_ADAPTERS = frozenset(
    {
        "anthropic",
        "cerebras",
        "claude",
        "cortensor",
        "echo",
        "groq",
        "ollama",
        "openai",
        "openrouter",
    }
)
SETUP_PRESET_IDS = frozenset(
    {
        "cortensor-portal",
        "cortensor-router",
        "gemini",
        "minimax",
        "kimi",
        "zai",
        "zai-coding",
        "deepseek",
        "qwen-dashscope",
        "xai",
        "mistral",
        "together",
        "custom-openai-compatible",
        "custom-anthropic-compatible",
    }
)
READ_PREFIXES = (
    "get_",
    "list_",
    "read_",
    "inspect_",
    "check_",
    "scan_",
    "lookup_",
    "fetch_",
    "find_",
    "query_",
    "show_",
)
IGNORED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "build",
        ".openminion",
    }
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI / OpenRouter key", re.compile(r"\bsk-(?:or-v1-|proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("Google / Gemini key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{24,}\b")),
    ("Raw 64-hex private key", re.compile(r"\b0x[a-fA-F0-9]{64}\b")),
)

ABS_MACHINE_PATH_RE = re.compile(
    r"^(?:[A-Za-z]:\\Users\\|/Users/|/home/|C:/Users/|D:/)"
)


def _rel_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _redact_match(text: str) -> str:
    if len(text) <= 12:
        return text[:3] + "***"
    return f"{text[:6]}...{text[-4:]}"


def _const_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _const_bool(node: ast.AST | None) -> bool | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return node.value
    return None


def _is_tool_decorator(node: ast.AST) -> tuple[bool, dict[str, ast.AST]]:
    if isinstance(node, ast.Name) and node.id == "tool":
        return True, {}
    if isinstance(node, ast.Attribute) and node.attr == "tool":
        return True, {}
    if isinstance(node, ast.Call):
        func = node.func
        is_match = (isinstance(func, ast.Name) and func.id == "tool") or (
            isinstance(func, ast.Attribute) and func.attr == "tool"
        )
        if is_match:
            kwargs = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            return True, kwargs
    return False, {}


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _extract_string_list(node: ast.AST | None) -> list[str] | None:
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return None
    out: list[str] = []
    for elt in node.elts:
        val = _const_str(elt)
        if val is not None:
            out.append(val)
    return out


def _extract_tool_names(node: ast.AST | None, func_to_tool: dict[str, str]) -> set[str]:
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return set()
    names: set[str] = set()
    for elt in node.elts:
        s = _const_str(elt)
        if s is not None:
            names.add(s)
        elif isinstance(elt, ast.Name):
            names.add(func_to_tool.get(elt.id, elt.id))
    return names


def _scan_python_file(path: Path, root: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    rel = _rel_posix(path, root)
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return findings

    # Line-based secret scan (OM006)
    for lineno, line in enumerate(source.splitlines(), start=1):
        for label, pattern in SECRET_PATTERNS:
            match = pattern.search(line)
            if match:
                findings.append(
                    AuditFinding(
                        rule_id="OM006",
                        severity="CRITICAL",
                        title=f"Hardcoded {label} detected in Python source",
                        file_path=rel,
                        line=lineno,
                        evidence=f"Matched {label}: {_redact_match(match.group(0))}",
                        recommendation="Remove hardcoded credentials and read from environment variables via api_key_env.",
                        sdk_reference="openminion.base.config / Hackathon #5 terms",
                    )
                )

    try:
        tree = ast.parse(source, filename=rel)
    except SyntaxError:
        return findings

    func_to_tool_name: dict[str, str] = {}
    agent_var_info: dict[str, dict[str, Any]] = {}

    # Pass 1: inspect @tool decorators
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                is_tool, kwargs = _is_tool_decorator(dec)
                if not is_tool:
                    continue
                declared_name = _const_str(kwargs.get("name")) or node.name
                func_to_tool_name[node.name] = declared_name

                min_scope_node = kwargs.get("min_scope")
                min_scope_val = _const_str(min_scope_node)
                idempotent_val = _const_bool(kwargs.get("idempotent"))

                # OM002: Invalid min_scope string (reproduces openminion #1105 hazard)
                if min_scope_val is not None and min_scope_val not in VALID_MIN_SCOPES:
                    findings.append(
                        AuditFinding(
                            rule_id="OM002",
                            severity="HIGH",
                            title=f"Invalid @tool min_scope={min_scope_val!r} on '{declared_name}'",
                            file_path=rel,
                            line=dec.lineno,
                            evidence=f"@tool(min_scope={min_scope_val!r}) on def {node.name}",
                            recommendation=(
                                f"Use one of {sorted(VALID_MIN_SCOPES)}. In OpenMinion 0.1.26, "
                                "typos in min_scope are accepted without error and silently change risk classification."
                            ),
                            sdk_reference="openminion.tools.decorator (issue #1105)",
                        )
                    )

                # OM001: Read-like tool missing min_scope="READ_ONLY" or idempotent=True
                if node.name.startswith(READ_PREFIXES):
                    missing_parts: list[str] = []
                    if min_scope_val != "READ_ONLY":
                        missing_parts.append('min_scope="READ_ONLY"')
                    if idempotent_val is not True:
                        missing_parts.append("idempotent=True")
                    if missing_parts:
                        findings.append(
                            AuditFinding(
                                rule_id="OM001",
                                severity="HIGH",
                                title=f"Read-like @tool '{declared_name}' missing {', '.join(missing_parts)}",
                                file_path=rel,
                                line=dec.lineno,
                                evidence=f"def {node.name}(...) decorated with @tool missing {', '.join(missing_parts)}",
                                recommendation=(
                                    'Declare @tool(min_scope="READ_ONLY", idempotent=True) on pure read tools; '
                                    "otherwise OpenMinion's default WRITE_SAFE policy pauses for confirmation."
                                ),
                                sdk_reference="openminion.tools.decorator.tool",
                            )
                        )

    # Pass 2: record Agent(...) assignments so we can trace Handoff & subagent()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if _call_name(node.value) == "Agent":
                kwargs = {kw.arg: kw.value for kw in node.value.keywords if kw.arg}
                info = {
                    "agent_id": _const_str(kwargs.get("agent_id")),
                    "instructions": _const_str(kwargs.get("instructions")),
                    "name": _const_str(kwargs.get("name")),
                    "line": node.lineno,
                }
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        agent_var_info[target.id] = info
        elif isinstance(node, ast.With):
            for item in node.items:
                if (
                    isinstance(item.context_expr, ast.Call)
                    and _call_name(item.context_expr) == "Agent"
                    and isinstance(item.optional_vars, ast.Name)
                ):
                    kwargs = {
                        kw.arg: kw.value
                        for kw in item.context_expr.keywords
                        if kw.arg
                    }
                    agent_var_info[item.optional_vars.id] = {
                        "agent_id": _const_str(kwargs.get("agent_id")),
                        "instructions": _const_str(kwargs.get("instructions")),
                        "name": _const_str(kwargs.get("name")),
                        "line": item.context_expr.lineno,
                    }

    # Pass 3: inspect Agent(...), Handoff(...), and subagent(...) calls
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        cname = _call_name(node)
        kwargs = {kw.arg: kw.value for kw in node.keywords if kw.arg}

        if cname == "Agent":
            # OM003: forced_tools not in declared tools / handoffs
            forced = _extract_string_list(kwargs.get("forced_tools"))
            if forced:
                declared = _extract_tool_names(kwargs.get("tools"), func_to_tool_name)
                handoffs_node = kwargs.get("handoffs")
                if isinstance(handoffs_node, (ast.List, ast.Tuple)):
                    for elt in handoffs_node.elts:
                        if isinstance(elt, ast.Call) and _call_name(elt) == "Handoff":
                            h_kw = {k.arg: k.value for k in elt.keywords if k.arg}
                            h_name = _const_str(h_kw.get("name"))
                            if h_name:
                                declared.add(h_name.strip())
                            elif "target" in h_kw and isinstance(h_kw["target"], ast.Name):
                                t_info = agent_var_info.get(h_kw["target"].id, {})
                                t_name = t_info.get("name") or "agent"
                                declared.add(f"transfer_to_{t_name}")
                if declared:
                    unknown = [t for t in forced if t not in declared]
                    if unknown:
                        findings.append(
                            AuditFinding(
                                rule_id="OM003",
                                severity="HIGH",
                                title=f"forced_tools references undeclared tool(s): {', '.join(unknown)}",
                                file_path=rel,
                                line=node.lineno,
                                evidence=f"forced_tools={forced!r} vs declared tools={sorted(declared)!r}",
                                recommendation=(
                                    "Ensure every tool in forced_tools is passed in tools=[...] or handoffs=[...]. "
                                    "In OpenMinion 0.1.26, unknown forced_tools entries are silently dropped."
                                ),
                                sdk_reference="openminion.api.agent.Agent (issue #1104)",
                            )
                        )

            # OM011: output_type without JSON guidance in literal/omitted instructions
            if "output_type" in kwargs and kwargs["output_type"] is not None:
                out_node = kwargs["output_type"]
                is_none = isinstance(out_node, ast.Constant) and out_node.value is None
                if not is_none:
                    instr_node = kwargs.get("instructions")
                    instr_val = _const_str(instr_node)
                    if instr_node is None or (instr_val is not None and "json" not in instr_val.lower()):
                        findings.append(
                            AuditFinding(
                                rule_id="OM011",
                                severity="LOW",
                                title="Agent(output_type=...) does not instruct model to emit JSON",
                                file_path=rel,
                                line=node.lineno,
                                evidence=f"output_type set with instructions={(instr_val or '')[:60]!r}",
                                recommendation=(
                                    "Include explicit JSON schema keys in instructions. OpenMinion 0.1.26 "
                                    "does not automatically inject output_type JSON schemas into provider requests."
                                ),
                                sdk_reference="openminion.api.agent.Agent._coerce_output (issue #853)",
                            )
                        )

        elif cname == "Handoff":
            # OM005: whitespace-only name, description, or target instructions/name
            h_name = _const_str(kwargs.get("name"))
            h_desc = _const_str(kwargs.get("description"))
            if h_name is not None and h_name != "" and not h_name.strip():
                findings.append(
                    AuditFinding(
                        rule_id="OM005",
                        severity="HIGH",
                        title="Handoff(name=...) is whitespace-only (resolves to empty tool name)",
                        file_path=rel,
                        line=node.lineno,
                        evidence=f"Handoff(name={h_name!r})",
                        recommendation="Pass a non-empty identifier for Handoff.name or omit it.",
                        sdk_reference="openminion.api.handoff.Handoff.resolved_name",
                    )
                )
            if h_desc is not None and h_desc != "" and not h_desc.strip():
                findings.append(
                    AuditFinding(
                        rule_id="OM005",
                        severity="HIGH",
                        title="Handoff(description=...) is whitespace-only (suppresses fallback description)",
                        file_path=rel,
                        line=node.lineno,
                        evidence=f"Handoff(description={h_desc!r})",
                        recommendation="Pass a concise non-empty description or omit description=.",
                        sdk_reference="openminion.api.handoff.Handoff.resolved_description",
                    )
                )
            target_node = kwargs.get("target") or (node.args[0] if node.args else None)
            if isinstance(target_node, ast.Name) and target_node.id in agent_var_info:
                t_info = agent_var_info[target_node.id]
                t_instr = t_info.get("instructions")
                t_name = t_info.get("name")
                if isinstance(t_instr, str) and t_instr != "" and not t_instr.strip() and not h_desc:
                    findings.append(
                        AuditFinding(
                            rule_id="OM005",
                            severity="HIGH",
                            title="Handoff target Agent has whitespace-only instructions (crashes with IndexError)",
                            file_path=rel,
                            line=node.lineno,
                            evidence=f"Handoff(target={target_node.id}) where target.instructions={t_instr!r}",
                            recommendation=(
                                "Provide non-empty instructions on the target Agent or explicit Handoff.description. "
                                "In OpenMinion 0.1.26, Handoff.resolved_description() raises IndexError on whitespace-only instructions."
                            ),
                            sdk_reference="openminion.api.handoff.Handoff.resolved_description (bug #1)",
                        )
                    )
                if isinstance(t_name, str) and t_name != "" and not t_name.strip() and not h_name:
                    findings.append(
                        AuditFinding(
                            rule_id="OM005",
                            severity="HIGH",
                            title="Handoff target Agent has whitespace-only name",
                            file_path=rel,
                            line=node.lineno,
                            evidence=f"Handoff(target={target_node.id}) where target.name={t_name!r}",
                            recommendation="Use a non-empty alphanumeric Agent.name so transfer_to_<name> is valid.",
                            sdk_reference="openminion.api.handoff.Handoff.resolved_name",
                        )
                    )

        elif cname == "subagent":
            # OM004: subagent(parent, ...) when parent has non-default agent_id
            parent_arg = node.args[0] if node.args else kwargs.get("parent")
            if isinstance(parent_arg, ast.Name) and parent_arg.id in agent_var_info:
                p_agent_id = agent_var_info[parent_arg.id].get("agent_id")
                has_model = "model" in kwargs and kwargs["model"] is not None
                if p_agent_id and p_agent_id not in {"default", "openminion"} and not has_model:
                    findings.append(
                        AuditFinding(
                            rule_id="OM004",
                            severity="MEDIUM",
                            title=f"subagent({parent_arg.id}) loses parent agent_id={p_agent_id!r}",
                            file_path=rel,
                            line=node.lineno,
                            evidence=f"parent={parent_arg.id} (agent_id={p_agent_id!r}) -> subagent() without model/profile propagation",
                            recommendation=(
                                "Set child.agent_id = parent.agent_id or pass explicit model= after subagent() creation. "
                                "In OpenMinion 0.1.26, subagent() omits parent.agent_id and routes child turns to default."
                            ),
                            sdk_reference="openminion.api.handoff.subagent (issue #949)",
                        )
                    )

    return findings


def _scan_agents_json(path: Path, root: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    rel = _rel_posix(path, root)
    try:
        raw_text = path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError):
        return findings

    if not isinstance(data, dict):
        return findings

    # OM006: Non-empty literal api_key in providers or model_connections
    providers = data.get("providers")
    if isinstance(providers, dict):
        for pname, pcfg in providers.items():
            if not isinstance(pcfg, dict):
                continue
            api_key = str(pcfg.get("api_key") or "").strip()
            if api_key and not api_key.startswith("${"):
                findings.append(
                    AuditFinding(
                        rule_id="OM006",
                        severity="CRITICAL",
                        title=f"Literal api_key committed in providers.{pname}",
                        file_path=rel,
                        line=1,
                        evidence=f"providers.{pname}.api_key = {_redact_match(api_key)!r}",
                        recommendation='Set "api_key": "" and reference an environment variable via "api_key_env".',
                        sdk_reference="openminion.base.config / secret hygiene",
                    )
                )

    # OM007: action_policy.mode == "bypass"
    root_policy = data.get("action_policy")
    if isinstance(root_policy, dict) and str(root_policy.get("mode") or "").lower() == "bypass":
        findings.append(
            AuditFinding(
                rule_id="OM007",
                severity="HIGH",
                title='Root action_policy.mode is set to "bypass"',
                file_path=rel,
                line=1,
                evidence='action_policy.mode = "bypass"',
                recommendation='Use "auto" with explicit READ_ONLY tools and an approval_callback instead of global bypass.',
                sdk_reference="openminion.modules.policy",
            )
        )

    agents = data.get("agents")
    if isinstance(agents, dict):
        for aid, acfg in agents.items():
            if not isinstance(acfg, dict):
                continue
            ap = acfg.get("action_policy")
            if isinstance(ap, dict) and str(ap.get("mode") or "").lower() == "bypass":
                findings.append(
                    AuditFinding(
                        rule_id="OM007",
                        severity="HIGH",
                        title=f'Agent "{aid}" enables action_policy.mode="bypass"',
                        file_path=rel,
                        line=1,
                        evidence=f'agents.{aid}.action_policy.mode = "bypass"',
                        recommendation="Restrict bypass to sandboxed dev runs; use approval_callback for write tools.",
                        sdk_reference="openminion.modules.policy",
                    )
                )
            prov = str(acfg.get("provider") or "").strip().lower()
            if prov == "echo":
                findings.append(
                    AuditFinding(
                        rule_id="OM009",
                        severity="MEDIUM",
                        title=f'Agent "{aid}" uses demo "echo" provider',
                        file_path=rel,
                        line=1,
                        evidence=f'agents.{aid}.provider = "echo"',
                        recommendation="Switch to a real model provider (e.g., cortensor, openrouter, openai, ollama) for real runs.",
                        sdk_reference="openminion.modules.llm.providers.factory",
                    )
                )
            elif prov in SETUP_PRESET_IDS:
                findings.append(
                    AuditFinding(
                        rule_id="OM009",
                        severity="HIGH",
                        title=f'Agent "{aid}" uses setup preset "{prov}" as runtime provider adapter',
                        file_path=rel,
                        line=1,
                        evidence=f'agents.{aid}.provider = "{prov}" (not in {sorted(RUNTIME_PROVIDER_ADAPTERS)})',
                        recommendation=(
                            f'OpenMinion 0.1.26 APIRuntime rejects setup preset IDs like "{prov}" in agents.<id>.provider. '
                            'Use "openai" (with base_url + api_key_env) for OpenAI-compatible presets such as '
                            'cortensor-portal/gemini, or "cortensor" for direct Cortensor Router.'
                        ),
                        sdk_reference="openminion.modules.llm.providers.factory._provider_settings_for_llmctl_bridge",
                    )
                )
            mc = acfg.get("model_connections")
            if isinstance(mc, dict):
                for cname, ccfg in mc.items():
                    if isinstance(ccfg, dict):
                        ov = ccfg.get("provider_config_overrides")
                        if isinstance(ov, dict):
                            ckey = str(ov.get("api_key") or "").strip()
                            if ckey and not ckey.startswith("${"):
                                findings.append(
                                    AuditFinding(
                                        rule_id="OM006",
                                        severity="CRITICAL",
                                        title=f"Literal api_key in agents.{aid}.model_connections.{cname}",
                                        file_path=rel,
                                        line=1,
                                        evidence=f"provider_config_overrides.api_key = {_redact_match(ckey)!r}",
                                        recommendation='Keep api_key empty ("") and load via api_key_env.',
                                        sdk_reference="openminion.base.config",
                                    )
                                )

    # OM008: Machine-specific absolute storage.path
    storage = data.get("storage")
    if isinstance(storage, dict):
        spath = str(storage.get("path") or "").strip()
        if spath and ABS_MACHINE_PATH_RE.match(spath):
            findings.append(
                AuditFinding(
                    rule_id="OM008",
                    severity="MEDIUM",
                    title="Machine-specific absolute storage.path committed in agents.json",
                    file_path=rel,
                    line=1,
                    evidence=f"storage.path = {spath!r}",
                    recommendation=(
                        "Use a relative path like '.openminion/state/openminion.db' or override via "
                        "OPENMINION_DATA_ROOT so configs stay portable and do not leak local usernames."
                    ),
                    sdk_reference="openminion setup / storage.path",
                )
            )

    # OM010: Cortensor provider hygiene
    if isinstance(providers, dict) and isinstance(providers.get("cortensor"), dict):
        cor = providers["cortensor"]
        timeout_s = cor.get("timeout_seconds")
        if isinstance(timeout_s, (int, float)) and timeout_s < 120:
            findings.append(
                AuditFinding(
                    rule_id="OM010",
                    severity="MEDIUM",
                    title=f"Cortensor provider timeout_seconds={timeout_s} is below recommended 120s floor",
                    file_path=rel,
                    line=1,
                    evidence=f"providers.cortensor.timeout_seconds = {timeout_s}",
                    recommendation="Set timeout_seconds >= 180 (default 420) for Cortensor decentralized inference.",
                    sdk_reference="openminion.modules.llm.providers.cortensor.adapter",
                )
            )
        empty_attempts = cor.get("empty_result_max_attempts")
        if isinstance(empty_attempts, int) and empty_attempts <= 0:
            findings.append(
                AuditFinding(
                    rule_id="OM010",
                    severity="HIGH",
                    title=f"Cortensor empty_result_max_attempts={empty_attempts} triggers AssertionError",
                    file_path=rel,
                    line=1,
                    evidence=f"providers.cortensor.empty_result_max_attempts = {empty_attempts}",
                    recommendation="Set empty_result_max_attempts >= 1 (default 3).",
                    sdk_reference="openminion.modules.llm.providers.cortensor.adapter.CortensorProvider.complete",
                )
            )
        base_url = str(cor.get("base_url") or "").strip()
        if (
            base_url.startswith("http://")
            and not base_url.startswith(("http://127.0.0.1", "http://localhost"))
        ):
            findings.append(
                AuditFinding(
                    rule_id="OM010",
                    severity="MEDIUM",
                    title="Non-loopback Cortensor endpoint uses unencrypted HTTP",
                    file_path=rel,
                    line=1,
                    evidence=f"providers.cortensor.base_url = {base_url!r}",
                    recommendation="Use https:// for remote Cortensor Router/Portal endpoints.",
                    sdk_reference="openminion.modules.llm.providers.cortensor",
                )
            )

    return findings


def _scan_pyproject(path: Path, root: Path) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    rel = _rel_posix(path, root)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return findings

    # OM012: Unpinned openminion dependency
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if re.search(r"""["']openminion["']""", stripped) or stripped == "openminion":
            findings.append(
                AuditFinding(
                    rule_id="OM012",
                    severity="LOW",
                    title="Unpinned openminion dependency",
                    file_path=rel,
                    line=lineno,
                    evidence=stripped,
                    recommendation='Pin to the tested 0.1.x release (e.g., "openminion==0.1.26") for reproducible runs.',
                    sdk_reference="OpenMinion 0.1.x compatibility contract",
                )
            )
    return findings


def _compute_readiness_score(findings: list[AuditFinding]) -> int:
    penalties = {"CRITICAL": 35, "HIGH": 15, "MEDIUM": 8, "LOW": 3}
    score = 100
    for f in findings:
        score -= penalties.get(f.severity, 5)
    return max(0, score)


def scan_repository(target_path: str | Path) -> ScanReport:
    """Walk a repository or single file and return deterministic, line-grounded findings."""
    root = Path(target_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Target path does not exist: {target_path}")

    files: list[Path]
    if root.is_file():
        files = [root]
        base = root.parent
    else:
        base = root
        files = []
        for item in sorted(root.rglob("*")):
            if item.is_dir():
                continue
            if any(part in IGNORED_DIRS for part in item.relative_to(root).parts):
                continue
            files.append(item)

    findings: list[AuditFinding] = []
    py_count = 0
    cfg_count = 0

    for file_path in files:
        name = file_path.name.lower()
        if file_path.suffix == ".py":
            py_count += 1
            findings.extend(_scan_python_file(file_path, base))
        elif name == "agents.json" or name.endswith(".agents.json"):
            cfg_count += 1
            findings.extend(_scan_agents_json(file_path, base))
        elif name in {"pyproject.toml", "requirements.txt"}:
            cfg_count += 1
            findings.extend(_scan_pyproject(file_path, base))

    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    findings.sort(key=lambda f: (severity_order.get(f.severity, 9), f.file_path, f.line, f.rule_id))

    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1

    return ScanReport(
        target=root.name,
        files_scanned=len(files),
        python_files_scanned=py_count,
        config_files_scanned=cfg_count,
        findings=findings,
        severity_counts=counts,
        readiness_score=_compute_readiness_score(findings),
    )
