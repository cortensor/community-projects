"""Deterministic Git, CI log, runbook Markdown, and OpenMinion config analyzers."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

from .models import (
    CIFailureFinding,
    ConfigReadinessFinding,
    GitCommitInfo,
    GitSummary,
    RunbookCheckResult,
    SecretLeakWarning,
)

_CODE_BLOCK_RE = re.compile(
    r"```(?:bash|sh|zsh|shell|console)?\n(.*?)```",
    re.DOTALL | re.IGNORECASE,
)
_PYTEST_FAILED_RE = re.compile(r"^FAILED\s+([^\s:]+)(?:::([^\s]+))?(?:\s+-\s+(.*))?$")
_TRACEBACK_FILE_RE = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+)')
_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+(401|403|413|429|500|502|503|504)\b")
_PROVIDER_ERROR_RE = re.compile(r"ProviderError:\s*([A-Za-z0-9_]+)")
_ENV_GET_RE = re.compile(
    r"""os\.(?:getenv|environ\.get)\(\s*["']([A-Z][A-Z0-9_]{2,})["']"""
)
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "generic_bearer_token",
        re.compile(r"(?i)Authorization:\s*Bearer\s+[A-Za-z0-9._-]{16,}"),
    ),
)

_PROVIDER_CREDENTIAL_ENVS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "groq": "GROQ_API_KEY",
    "cerebras": "CEREBRAS_API_KEY",
    "cortensor": "CORTENSOR_API_KEY",
    "cortensor-portal": "CORTENSOR_API_KEY",
    "cortensor-router": "CORTENSOR_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "ollama": "",
    "echo": "",
}


def _run_git(repo_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def analyze_git_repo(repo_path: Path, *, max_commits: int = 10) -> GitSummary:
    """Inspect a local Git repository in read-only mode."""
    resolved = repo_path.expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        return GitSummary(
            repo_path=str(resolved),
            is_git_repo=False,
            risk_flags=["target_directory_missing"],
        )

    probe = _run_git(resolved, "rev-parse", "--is-inside-work-tree")
    if probe.returncode != 0 or probe.stdout.strip().lower() != "true":
        return GitSummary(
            repo_path=str(resolved),
            is_git_repo=False,
            risk_flags=["not_a_git_repository"],
        )

    branch = _run_git(resolved, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    head_sha = _run_git(resolved, "rev-parse", "--short", "HEAD").stdout.strip()
    status_out = _run_git(resolved, "status", "--porcelain").stdout
    dirty_files = [
        line[3:].strip() for line in status_out.splitlines() if line.strip()
    ]

    bounded = max(1, min(int(max_commits), 30))
    log_out = _run_git(
        resolved,
        "log",
        f"-n{bounded}",
        "--format=%H|%h|%an|%cs|%s",
    ).stdout

    commits: list[GitCommitInfo] = []
    risk_flags: list[str] = []
    for raw_line in log_out.splitlines():
        parts = raw_line.split("|", 4)
        if len(parts) != 5:
            continue
        sha, short_sha, author, date_str, subject = parts
        commits.append(
            GitCommitInfo(
                sha=sha,
                short_sha=short_sha,
                author=author,
                date=date_str,
                subject=subject,
            )
        )
        lowered_subject = subject.lower()
        if any(
            token in lowered_subject
            for token in ("hotfix", "workaround", "skip", "disable", "force")
        ):
            risk_flags.append(f"risky_commit_message:{short_sha}")

    if any(
        Path(item).name == ".env" or item.endswith(".pem") for item in dirty_files
    ):
        risk_flags.append("sensitive_untracked_or_modified_file")
    if (resolved / ".env").exists():
        risk_flags.append("dotenv_file_present_in_repo")
    if dirty_files:
        risk_flags.append(f"dirty_working_tree:{len(dirty_files)}")

    return GitSummary(
        repo_path=str(resolved),
        is_git_repo=True,
        branch=branch,
        head_sha=head_sha,
        dirty_files=dirty_files,
        recent_commits=commits,
        risk_flags=sorted(set(risk_flags)),
    )


def scan_text_for_secret_leaks(
    text: str, *, location: str
) -> list[SecretLeakWarning]:
    """Detect credential-shaped strings without capturing or echoing secret values."""
    warnings: list[SecretLeakWarning] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for pattern_id, regex in _SECRET_PATTERNS:
            if regex.search(line):
                warnings.append(
                    SecretLeakWarning(
                        pattern_id=pattern_id,
                        line_number=line_no,
                        location=location,
                        note=f"Matched {pattern_id} pattern on line {line_no} (redacted).",
                    )
                )
    return warnings


def _redact_secret_spans(text: str) -> str:
    sanitized = text
    for pattern_id, regex in _SECRET_PATTERNS:
        sanitized = regex.sub(f"[REDACTED:{pattern_id}]", sanitized)
    return sanitized


def analyze_ci_log(
    log_text: str, *, log_location: str = "ci.log"
) -> tuple[list[CIFailureFinding], list[SecretLeakWarning]]:
    """Extract structured CI, pytest, dependency, and gateway failures from log text."""
    findings: list[CIFailureFinding] = []
    lines = log_text.splitlines()
    last_trace_file = ""
    last_trace_line = 0

    for idx, raw_line in enumerate(lines, start=1):
        raw_stripped = raw_line.strip()
        if not raw_stripped:
            continue
        line = _redact_secret_spans(raw_stripped)

        trace_match = _TRACEBACK_FILE_RE.search(line)
        if trace_match:
            last_trace_file = trace_match.group(1)
            last_trace_line = int(trace_match.group(2))

        pytest_match = _PYTEST_FAILED_RE.match(line)
        if pytest_match:
            test_file = pytest_match.group(1)
            test_name = pytest_match.group(2) or ""
            reason = (pytest_match.group(3) or "").strip()
            findings.append(
                CIFailureFinding(
                    category="pytest_failure",
                    severity="high",
                    signature=f"{test_file}::{test_name}" if test_name else test_file,
                    line_number=idx,
                    file_path=test_file,
                    excerpt=reason[:160] or line[:160],
                )
            )
            continue

        if any(
            err in line
            for err in (
                "ModuleNotFoundError:",
                "ImportError:",
                "AssertionError:",
                "SyntaxError:",
                "FileNotFoundError:",
                "ValidationError:",
            )
        ):
            findings.append(
                CIFailureFinding(
                    category="python_exception",
                    severity="high",
                    signature=line.split(":", 1)[0],
                    line_number=idx,
                    file_path=last_trace_file,
                    excerpt=f"{line[:140]} (trace line {last_trace_line})"
                    if last_trace_file
                    else line[:160],
                )
            )
            continue

        http_match = _HTTP_STATUS_RE.search(line)
        provider_match = _PROVIDER_ERROR_RE.search(line) if http_match is None else None
        if http_match or provider_match:
            if http_match is not None:
                status_code = http_match.group(1)
                signature = f"HTTP {status_code}"
                severity = "critical" if status_code in {"401", "403"} else "high"
            else:
                assert provider_match is not None
                signature = provider_match.group(1)
                severity = "high"
            findings.append(
                CIFailureFinding(
                    category="provider_or_gateway_error",
                    severity=severity,  # type: ignore[arg-type]
                    signature=signature,
                    line_number=idx,
                    file_path=last_trace_file,
                    excerpt=line[:160],
                )
            )
            continue

        if "ERROR:" in line or "FATAL:" in line or "exit code 1" in line.lower():
            findings.append(
                CIFailureFinding(
                    category="build_or_command_error",
                    severity="medium",
                    signature="command_error",
                    line_number=idx,
                    file_path=last_trace_file,
                    excerpt=line[:160],
                )
            )

    secret_warnings = scan_text_for_secret_leaks(log_text, location=log_location)
    return findings, secret_warnings


def _extract_referenced_paths(command_line: str) -> list[str]:
    try:
        tokens = shlex.split(command_line, comments=True)
    except ValueError:
        tokens = command_line.split()
    candidates: list[str] = []
    for token in tokens:
        cleaned = token.strip().strip(";,")
        if not cleaned or cleaned.startswith("-") or "://" in cleaned:
            continue
        if cleaned.startswith("$") or cleaned in {"&&", "||", "|"}:
            continue
        if "/" in cleaned or cleaned.endswith(
            (".py", ".sh", ".json", ".yml", ".yaml", ".toml", ".md", ".txt")
        ):
            if any(ch in cleaned for ch in ("*", "{", "}", "<", ">", "=")):
                continue
            candidates.append(cleaned)
    return candidates


def verify_runbook_markdown(
    repo_path: Path, *, doc_file: str = "README.md"
) -> RunbookCheckResult:
    """Verify shell commands and env-var docs inside a runbook/README against repo files."""
    resolved_repo = repo_path.expanduser().resolve()
    doc_path = (resolved_repo / doc_file).resolve()
    if not doc_path.exists() or not doc_path.is_file():
        return RunbookCheckResult(
            doc_path=str(doc_path),
            commands_checked=0,
            drift_warnings=[f"missing_doc_file:{doc_file}"],
        )

    markdown = doc_path.read_text(encoding="utf-8", errors="replace")
    commands_checked = 0
    missing_paths: set[str] = set()
    drift_warnings: list[str] = []

    for match in _CODE_BLOCK_RE.finditer(markdown):
        block = match.group(1)
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            commands_checked += 1
            for candidate in _extract_referenced_paths(line):
                if (
                    candidate.startswith("~")
                    or candidate.startswith("/")
                    or candidate.startswith(".venv/")
                ):
                    continue
                if candidate.startswith("apps/") and (resolved_repo / "src").exists():
                    # Ignore repo-root copy/PR paths when running inside an app folder.
                    continue
                target = (resolved_repo / candidate).resolve()
                if not target.exists():
                    missing_paths.add(candidate)

    env_example_path = resolved_repo / ".env.example"
    env_example_keys: set[str] = set()
    if env_example_path.exists():
        for raw_line in env_example_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            env_example_keys.add(stripped.split("=", 1)[0].strip())

    code_env_keys: set[str] = set()
    for py_file in resolved_repo.rglob("*.py"):
        if ".venv" in py_file.parts or "tests" in py_file.parts:
            continue
        text = py_file.read_text(encoding="utf-8", errors="replace")
        code_env_keys.update(_ENV_GET_RE.findall(text))

    undocumented_env = sorted(key for key in code_env_keys if key not in markdown)
    missing_env_examples = sorted(
        key for key in code_env_keys if env_example_path.exists() and key not in env_example_keys
    )

    if missing_paths:
        drift_warnings.append(
            f"runbook_references_missing_paths:{len(missing_paths)}"
        )
    if missing_env_examples:
        drift_warnings.append(
            f"code_env_vars_missing_from_env_example:{len(missing_env_examples)}"
        )

    return RunbookCheckResult(
        doc_path=str(doc_path),
        commands_checked=commands_checked,
        missing_paths=sorted(missing_paths),
        undocumented_env_vars=undocumented_env,
        missing_env_examples=missing_env_examples,
        drift_warnings=drift_warnings,
    )


def inspect_openminion_config(config_path: Path) -> ConfigReadinessFinding:
    """Validate OpenMinion agents.json fields and Cortensor-specific readiness traps."""
    resolved = config_path.expanduser().resolve()
    if not resolved.exists() or not resolved.is_file():
        return ConfigReadinessFinding(
            config_path=str(resolved),
            exists=False,
            warnings=["config_file_missing"],
        )

    try:
        raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ConfigReadinessFinding(
            config_path=str(resolved),
            exists=True,
            warnings=[f"invalid_json:{exc.msg}"],
        )

    warnings: list[str] = []
    default_agent = str(raw.get("default_agent") or "default").strip()
    agents = raw.get("agents") if isinstance(raw.get("agents"), dict) else {}
    agent_cfg = agents.get(default_agent) if isinstance(agents.get(default_agent), dict) else {}
    provider = str(agent_cfg.get("provider") or "").strip()

    if "model" in agent_cfg and "provider_config_overrides" not in agent_cfg:
        warnings.append(
            "unsupported_agents_model_key_trap: move model to providers.<id>.model or provider_config_overrides.model"
        )

    providers = raw.get("providers") if isinstance(raw.get("providers"), dict) else {}
    provider_cfg = (
        providers.get(provider) if isinstance(providers.get(provider), dict) else {}
    )
    model = str(provider_cfg.get("model") or "").strip()
    timeout_raw = provider_cfg.get("timeout_seconds")
    timeout_seconds = int(timeout_raw) if isinstance(timeout_raw, int) else None

    if provider == "cortensor" or "cortensor" in str(provider_cfg.get("base_url", "")).lower():
        if timeout_seconds is None or timeout_seconds < 420:
            warnings.append(
                f"cortensor_timeout_too_low:{timeout_seconds or 'default_60s'} (recommend >=420s)"
            )
    elif provider == "ollama" and (timeout_seconds is None or timeout_seconds < 120):
        warnings.append(
            f"ollama_timeout_may_be_tight_for_tools:{timeout_seconds or 'default_60s'} (recommend >=120s)"
        )

    auth_env_name = str(
        provider_cfg.get("api_key_env") or _PROVIDER_CREDENTIAL_ENVS.get(provider, "")
    ).strip()
    auth_env_configured = bool(os.getenv(auth_env_name)) if auth_env_name else True
    if auth_env_name and not auth_env_configured and not str(provider_cfg.get("api_key") or "").strip():
        warnings.append(f"auth_env_unset:{auth_env_name}")

    if str(provider_cfg.get("api_key") or "").strip():
        warnings.append("inline_api_key_in_config_json: prefer env var via api_key_env")

    return ConfigReadinessFinding(
        config_path=str(resolved),
        exists=True,
        default_agent=default_agent,
        provider=provider,
        model=model,
        timeout_seconds=timeout_seconds,
        auth_env_name=auth_env_name,
        auth_env_configured=auth_env_configured,
        warnings=warnings,
    )
