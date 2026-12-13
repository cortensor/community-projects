"""Real @openminion.tool domain tools spanning READ_ONLY and WRITE_SAFE risk scopes.

Note on OpenMinion 0.1.26 behavior:
Decorating instance methods with ``@openminion.tool`` currently fails at runtime because
``self`` is not bound in ``derive_tool_specs`` (see upstream openminion#1131). Therefore,
we define top-level functions via ``build_audit_tools(...)`` closures bound safely to explicit
workspace roots.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from openminion import tool
import yaml

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build", ".openminion"}

_SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("DISABLE_SECURITY_POLICY", re.compile(r"OPENMINION_DISABLE_SECURITY_POLICY\s*=\s*(1|true|yes)", re.I)),
    ("OPENAI_STYLE_KEY", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b")),
    ("PRIVATE_KEY_HEADER", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("INLINE_API_KEY_VALUE", re.compile(r'^\s*(?:api_key|CORTENSOR_API_KEY)\s*[:=]\s*["\']?[A-Za-z0-9_-]{12,}', re.M)),
)


@dataclass
class WorkspaceContext:
    """Confined directory bounds for tool execution."""

    target_root: Path
    output_root: Path


def _resolve_within(root: Path, candidate: str) -> Path:
    resolved_root = root.resolve()
    target = (resolved_root / candidate).resolve() if not Path(candidate).is_absolute() else Path(candidate).resolve()
    try:
        target.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"Path {candidate!r} escapes allowed root {resolved_root}") from exc
    return target


def _iter_workspace_files(root: Path, *, max_files: int = 250) -> list[Path]:
    files: list[Path] = []
    if not root.exists():
        return files
    for path in sorted(root.rglob("*")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
            if len(files) >= max_files:
                break
    return files


def scan_workspace_impl(target_root: Path) -> dict[str, Any]:
    """Deterministically inspect workspace layout and Cortensor/OpenMinion release readiness."""
    resolved = target_root.resolve()
    if not resolved.exists() or not resolved.is_dir():
        return {"ok": False, "error": f"Workspace directory not found: {resolved}"}

    files = _iter_workspace_files(resolved)
    rel_paths = [str(f.relative_to(resolved)).replace("\\", "/") for f in files]
    expected = ("README.md", "LICENSE", "STATUS.md", "RELEASE.md", "PROJECTS.yml")
    present = [name for name in expected if (resolved / name).exists()]
    missing = [name for name in expected if name not in present]

    manifests = [
        name
        for name in ("pyproject.toml", "requirements.txt", "package.json", "openminion.yaml", "openminion.yml")
        if (resolved / name).exists()
    ]
    return {
        "ok": True,
        "workspace_name": resolved.name,
        "file_count": len(rel_paths),
        "sample_files": rel_paths[:40],
        "manifests": manifests,
        "present_cortensor_docs": present,
        "missing_cortensor_docs": missing,
    }


def audit_secrets_impl(target_root: Path) -> dict[str, Any]:
    """Scan workspace text files for risky env flags or plaintext secret-like values (always redacted)."""
    resolved = target_root.resolve()
    if not resolved.exists() or not resolved.is_dir():
        return {"ok": False, "error": f"Workspace directory not found: {resolved}", "findings": []}

    findings: list[dict[str, Any]] = []
    scanned = 0
    for file_path in _iter_workspace_files(resolved):
        if file_path.suffix.lower() in {".png", ".jpg", ".mp4", ".pyc", ".db", ".sqlite", ".zip"}:
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        rel = str(file_path.relative_to(resolved)).replace("\\", "/")
        for idx, line in enumerate(text.splitlines(), 1):
            for rule_name, pattern in _SECRET_RULES:
                match = pattern.search(line)
                if not match:
                    continue
                severity = "CRITICAL" if rule_name in {"PRIVATE_KEY_HEADER", "OPENAI_STYLE_KEY", "GITHUB_TOKEN", "GOOGLE_API_KEY"} else "HIGH"
                findings.append(
                    {
                        "rule": rule_name,
                        "severity": severity,
                        "file": rel,
                        "line": idx,
                        "preview": f"<REDACTED:{len(match.group(0))}chars>",
                    }
                )
    return {
        "ok": True,
        "files_scanned": scanned,
        "finding_count": len(findings),
        "findings": findings,
    }


def inspect_config_impl(target_root: Path, config_rel_path: str = "openminion.yaml") -> dict[str, Any]:
    """Inspect OpenMinion YAML/JSON config for security posture & Cortensor session_id defaults."""
    resolved = target_root.resolve()
    cfg_path = _resolve_within(resolved, config_rel_path)
    if not cfg_path.exists():
        # Check common alternate names before reporting absent
        for alt in ("openminion.yml", "openminion.json"):
            cand = resolved / alt
            if cand.exists():
                cfg_path = cand
                break
    if not cfg_path.exists():
        return {"ok": False, "error": f"Config file not found at {config_rel_path}", "warnings": []}

    raw_text = cfg_path.read_text(encoding="utf-8-sig")
    if cfg_path.suffix.lower() == ".json":
        parsed = json.loads(raw_text)
    else:
        parsed = yaml.safe_load(raw_text) or {}

    warnings: list[dict[str, str]] = []
    providers = parsed.get("providers") or {}
    if isinstance(providers, dict):
        for pname, pval in providers.items():
            if not isinstance(pval, dict):
                continue
            if pval.get("api_key"):
                warnings.append(
                    {
                        "severity": "HIGH",
                        "code": "INLINE_PROVIDER_API_KEY",
                        "detail": f"providers.{pname}.api_key sets an inline key; prefer api_key_env.",
                    }
                )
            if pname == "cortensor":
                if int(pval.get("session_id", 1) or 1) == 1:
                    warnings.append(
                        {
                            "severity": "MEDIUM",
                            "code": "DEFAULT_CORTENSOR_SESSION_ID",
                            "detail": "providers.cortensor.session_id is 1 (upstream default); set an explicit provisioned session_id.",
                        }
                    )
                if not pval.get("base_url"):
                    warnings.append(
                        {
                            "severity": "MEDIUM",
                            "code": "MISSING_CORTENSOR_BASE_URL",
                            "detail": "providers.cortensor.base_url is not specified.",
                        }
                    )

    agents = parsed.get("agents")
    if not agents:
        warnings.append(
            {
                "severity": "HIGH",
                "code": "EMPTY_AGENTS_CATALOG",
                "detail": "agents mapping is empty; APIRuntime.from_config() in OpenMinion 0.1.26 raises ConfigValidationError.",
            }
        )

    return {
        "ok": True,
        "config_file": str(cfg_path.relative_to(resolved)).replace("\\", "/"),
        "active_provider": providers.get("active") if isinstance(providers, dict) else None,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def probe_endpoint_impl(url: str, *, timeout_seconds: float = 5.0) -> dict[str, Any]:
    """Safely probe an HTTP(S) model/router URL without transmitting secret headers."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "reachable": False, "error": f"Invalid HTTP(S) URL: {url!r}"}

    started = time.perf_counter()
    try:
        resp = httpx.get(url.strip(), timeout=timeout_seconds)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "ok": True,
            "reachable": True,
            "host": parsed.netloc,
            "status_code": resp.status_code,
            "latency_ms": elapsed_ms,
        }
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "ok": True,
            "reachable": False,
            "host": parsed.netloc,
            "error": type(exc).__name__,
            "latency_ms": elapsed_ms,
        }


def build_audit_tools(ctx: WorkspaceContext) -> list[Any]:
    """Construct the 5 @openminion.tool functions bound safely to ``ctx``."""

    @tool(
        name="scan_workspace_layout",
        description="Inventory workspace files, manifests, and Cortensor release documentation (README, LICENSE, STATUS, RELEASE, PROJECTS.yml).",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def scan_workspace_layout(subpath: str = ".") -> str:
        target = _resolve_within(ctx.target_root, subpath)
        return json.dumps(scan_workspace_impl(target), indent=2)

    @tool(
        name="audit_secret_hygiene",
        description="Scan workspace text files for plaintext secrets, private keys, or disabled security policy flags (redacts values).",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def audit_secret_hygiene(subpath: str = ".") -> str:
        target = _resolve_within(ctx.target_root, subpath)
        return json.dumps(audit_secrets_impl(target), indent=2)

    @tool(
        name="inspect_openminion_config",
        description="Inspect openminion.yaml/yml/json for empty agents catalog, inline api_key, or default Cortensor session_id=1.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def inspect_openminion_config(config_path: str = "openminion.yaml") -> str:
        return json.dumps(inspect_config_impl(ctx.target_root, config_path), indent=2)

    @tool(
        name="probe_router_health",
        description="Check HTTP reachability and latency of a Cortensor router or OpenAI-compatible health endpoint without sending credentials.",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def probe_router_health(url: str) -> str:
        return json.dumps(probe_endpoint_impl(url), indent=2)

    @tool(
        name="write_audit_report",
        description="Write the final redacted Markdown audit report into the configured output directory (requires ActionPolicy approval).",
        min_scope="WRITE_SAFE",
        idempotent=False,
    )
    def write_audit_report(filename: str, markdown_content: str) -> str:
        safe_name = Path(filename).name
        if not safe_name.endswith(".md"):
            safe_name = f"{safe_name}.md"
        ctx.output_root.mkdir(parents=True, exist_ok=True)
        out_path = _resolve_within(ctx.output_root, safe_name)
        out_path.write_text(markdown_content, encoding="utf-8")
        return json.dumps(
            {
                "ok": True,
                "written_file": safe_name,
                "bytes_written": len(markdown_content.encode("utf-8")),
            },
            indent=2,
        )

    return [
        scan_workspace_layout,
        audit_secret_hygiene,
        inspect_openminion_config,
        probe_router_health,
        write_audit_report,
    ]
