"""Deterministic static scanner & hardened patch builder for .mcp.json configurations."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from pathlib import Path
from typing import Any

SERVER_CATALOG: dict[str, dict[str, Any]] = {
    "github": {"tools": 26, "tokens_per_tool": 195, "risk": "broad repo/PR write scope"},
    "postgres": {"tools": 8, "tokens_per_tool": 170, "risk": "direct SQL execution surface"},
    "filesystem": {"tools": 11, "tokens_per_tool": 160, "risk": "local filesystem read/write"},
    "playwright": {"tools": 22, "tokens_per_tool": 210, "risk": "unrestricted browser/cookie access"},
    "slack": {"tools": 14, "tokens_per_tool": 185, "risk": "workspace message exfiltration"},
    "notion": {"tools": 19, "tokens_per_tool": 205, "risk": "high schema bloat + org docs"},
    "stripe": {"tools": 24, "tokens_per_tool": 215, "risk": "live billing & refund surface"},
    "puppeteer": {"tools": 9, "tokens_per_tool": 180, "risk": "deprecated browser automation"},
    "fetch": {"tools": 2, "tokens_per_tool": 140, "risk": "SSRF if unguarded"},
    "memory": {"tools": 9, "tokens_per_tool": 155, "risk": "cross-session prompt persistence"},
}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("database_credential_uri", re.compile(r"postgres(?:ql)?://[^:\s]+:[^@\s]+@", re.IGNORECASE)),
    (
        "hardcoded_secret_env",
        re.compile(
            r'(?:token|secret|password|api[_-]?key)["\']?\s*[:=]\s*["\'](?!\$\{|<|YOUR_|REDACTED)[^\s"\']{10,}',
            re.IGNORECASE,
        ),
    ),
]


def scan_config_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Audit an in-memory .mcp.json dictionary for secrets, scope risks, and schema bloat."""
    servers = raw.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("Expected 'mcpServers' object in MCP configuration.")

    serialized = json.dumps(raw, sort_keys=True)
    fingerprint = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]

    findings: list[dict[str, Any]] = []
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(serialized):
            findings.append(
                {
                    "severity": "HIGH",
                    "category": label,
                    "message": f"Detected potential plaintext credential matching {label}. Replace with ${{ENV_VAR}} indirection.",
                }
            )

    server_rows: list[dict[str, Any]] = []
    total_tools = 0
    total_tokens = 0

    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        key = re.sub(r"[^a-z]", "", name.lower())
        known = next((meta for k, meta in SERVER_CATALOG.items() if k in key), None)
        tools_est = int(known["tools"]) if known else 10
        tokens_est = int(known["tools"] * known["tokens_per_tool"]) if known else 1750
        total_tools += tools_est
        total_tokens += tokens_est

        args = cfg.get("args", [])
        root_mount = isinstance(args, list) and any(str(a).strip() == "/" for a in args)
        if root_mount:
            findings.append(
                {
                    "severity": "HIGH",
                    "category": "root_filesystem_mount",
                    "server": name,
                    "message": f"Server '{name}' mounts root directory '/'. Restrict to './workspace'.",
                }
            )

        env_map = cfg.get("env", {}) if isinstance(cfg.get("env"), dict) else {}
        hardcoded_keys = [
            k
            for k, v in env_map.items()
            if isinstance(v, str)
            and len(v) > 8
            and not v.startswith("${")
            and not v.startswith("<")
            and "REDACTED" not in v
        ]
        if hardcoded_keys:
            findings.append(
                {
                    "severity": "HIGH",
                    "category": "plaintext_env_secret",
                    "server": name,
                    "message": f"Server '{name}' hardcodes env keys: {', '.join(hardcoded_keys)}.",
                }
            )

        server_rows.append(
            {
                "name": name,
                "command": cfg.get("command", "remote"),
                "estimated_tools": tools_est,
                "estimated_schema_tokens": tokens_est,
                "root_mount_risk": root_mount,
                "hardcoded_env_keys": hardcoded_keys,
                "risk_note": known["risk"] if known else "custom/unverified server",
            }
        )

    server_rows.sort(key=lambda r: r["estimated_schema_tokens"], reverse=True)
    budget_pct = round((total_tokens / 128_000) * 100.0, 2)
    if total_tokens > 10_000:
        findings.append(
            {
                "severity": "MEDIUM",
                "category": "context_window_bloat",
                "message": f"Total MCP schema overhead is ~{total_tokens:,} tokens ({budget_pct}% of a 128k context window).",
            }
        )

    high_count = sum(1 for f in findings if f["severity"] == "HIGH")
    return {
        "fingerprint": fingerprint,
        "server_count": len(server_rows),
        "total_estimated_tools": total_tools,
        "total_estimated_schema_tokens": total_tokens,
        "context_budget_pct_128k": budget_pct,
        "high_severity_count": high_count,
        "findings": findings,
        "servers": server_rows,
    }


def scan_config_file(config_path: str | Path) -> dict[str, Any]:
    """Load and audit a .mcp.json file from disk."""
    p = Path(config_path)
    raw = json.loads(p.read_text(encoding="utf-8-sig"))
    report = scan_config_dict(raw)
    report["source_path"] = str(p.resolve())
    return report


def build_hardened_config(raw: dict[str, Any], max_servers: int = 3) -> dict[str, Any]:
    """Produce a hardened, token-budgeted .mcp.json removing secrets and root mounts."""
    report = scan_config_dict(raw)
    servers = raw.get("mcpServers", {})
    cheapest = sorted(report["servers"], key=lambda r: r["estimated_schema_tokens"])
    keep_names = {row["name"] for row in cheapest[: max(1, min(max_servers, len(cheapest)))]}

    hardened: dict[str, Any] = {}
    for name, cfg in servers.items():
        if name not in keep_names or not isinstance(cfg, dict):
            continue
        new_cfg = dict(cfg)
        if isinstance(new_cfg.get("env"), dict):
            new_cfg["env"] = {k: f"${{{k}}}" for k in new_cfg["env"]}
        if isinstance(new_cfg.get("args"), list):
            new_cfg["args"] = ["./workspace" if str(a).strip() == "/" else a for a in new_cfg["args"]]
        hardened[name] = new_cfg

    return {"mcpServers": hardened}


def compute_hardened_diff(config_path: str | Path, max_servers: int = 3) -> dict[str, Any]:
    """Compute hardened replacement config, token savings, and unified diff preview."""
    p = Path(config_path)
    raw = json.loads(p.read_text(encoding="utf-8-sig"))
    before_report = scan_config_dict(raw)
    hardened = build_hardened_config(raw, max_servers=max_servers)
    after_report = scan_config_dict(hardened)

    before_lines = json.dumps(raw, indent=2).splitlines(keepends=True)
    after_lines = json.dumps(hardened, indent=2).splitlines(keepends=True)
    diff_text = "".join(
        difflib.unified_diff(before_lines, after_lines, fromfile=f"a/{p.name}", tofile=f"b/{p.name}.hardened")
    )

    tokens_saved = max(0, before_report["total_estimated_schema_tokens"] - after_report["total_estimated_schema_tokens"])
    return {
        "before_tokens": before_report["total_estimated_schema_tokens"],
        "after_tokens": after_report["total_estimated_schema_tokens"],
        "tokens_saved": tokens_saved,
        "before_high_findings": before_report["high_severity_count"],
        "after_high_findings": after_report["high_severity_count"],
        "kept_servers": sorted(hardened["mcpServers"].keys()),
        "removed_servers": sorted(set(raw.get("mcpServers", {}).keys()) - set(hardened["mcpServers"].keys())),
        "hardened_config": hardened,
        "unified_diff": diff_text,
    }
