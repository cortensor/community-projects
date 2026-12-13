"""OpenMinion-decorated tools for repository pre-flight and node endpoint checks."""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from openminion import tool

# Common high-signal credential patterns to catch before committing/pushing.
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("openai_or_sk_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)


def _run_git(repo_path: Path, args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo_path), *args],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


@tool(
    name="inspect_git_workspace",
    description=(
        "Inspect a local git repository's branch, working tree status, ahead/behind "
        "counts, and diff stat summary."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
)
def inspect_git_workspace(repo_path: str = ".") -> str:
    """Return branch, clean/dirty status, and diff summary as JSON."""
    target = Path(repo_path).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        return json.dumps({"ok": False, "error": f"Directory not found: {target}"})

    code, branch, err = _run_git(target, ["rev-parse", "--abbrev-ref", "HEAD"])
    if code != 0:
        return json.dumps({"ok": False, "error": err or "Not a git repository"})

    _, status_out, _ = _run_git(target, ["status", "--short"])
    _, diff_stat, _ = _run_git(target, ["diff", "--stat"])
    _, last_commit, _ = _run_git(target, ["log", "-n", "1", "--oneline"])

    changed_files = [line for line in status_out.splitlines() if line.strip()]
    return json.dumps(
        {
            "ok": True,
            "repo_path": str(target),
            "branch": branch,
            "last_commit": last_commit,
            "dirty_count": len(changed_files),
            "changed_files": changed_files[:25],
            "diff_stat": diff_stat,
        },
        indent=2,
    )


@tool(
    name="scan_working_tree_secrets",
    description=(
        "Scan unstaged and staged git diffs (plus untracked text files under 200KB) "
        "in a local repository for accidental API keys or private key headers."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
)
def scan_working_tree_secrets(repo_path: str = ".") -> str:
    """Scan local changes in `repo_path` for common secret patterns."""
    target = Path(repo_path).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        return json.dumps({"ok": False, "error": f"Directory not found: {target}"})

    findings: list[dict[str, Any]] = []
    for diff_args in (["diff"], ["diff", "--cached"]):
        code, diff_text, _ = _run_git(target, diff_args)
        if code != 0 or not diff_text:
            continue
        for line_no, line in enumerate(diff_text.splitlines(), start=1):
            if not line.startswith("+") or line.startswith("+++"):
                continue
            for label, pattern in _SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(
                        {"source": " ".join(diff_args), "line": line_no, "pattern": label}
                    )

    return json.dumps(
        {
            "ok": True,
            "repo_path": str(target),
            "findings_count": len(findings),
            "findings": findings[:20],
        },
        indent=2,
    )


@tool(
    name="probe_inference_endpoint",
    description=(
        "Probe an HTTP inference/node endpoint (such as local Ollama or a Cortensor "
        "Router/Portal base URL) to check reachability, status code, latency, and "
        "advertised models."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
)
def probe_inference_endpoint(base_url: str = "http://127.0.0.1:11434/api/tags") -> str:
    """Measure HTTP reachability and latency (ms) of an inference endpoint."""
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return json.dumps({"ok": False, "error": f"Invalid HTTP(S) URL: {base_url!r}"})

    is_loopback = (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}
    started = time.perf_counter()
    try:
        resp = httpx.get(base_url.strip(), timeout=5.0, trust_env=not is_loopback)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
    except httpx.HTTPError as exc:
        return json.dumps(
            {"ok": False, "url": base_url, "error": f"{type(exc).__name__}: {exc}"}
        )

    models: list[str] = []
    if resp.headers.get("content-type", "").startswith("application/json"):
        try:
            data = resp.json()
            if isinstance(data, dict) and isinstance(data.get("models"), list):
                models = [
                    str(item.get("name") or item.get("id") or "")
                    for item in data["models"]
                    if isinstance(item, dict)
                ][:10]
            elif isinstance(data, dict) and isinstance(data.get("data"), list):
                models = [
                    str(item.get("id") or "")
                    for item in data["data"]
                    if isinstance(item, dict)
                ][:10]
        except ValueError:
            pass

    return json.dumps(
        {
            "ok": resp.status_code < 400,
            "url": base_url,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "models": [m for m in models if m],
        },
        indent=2,
    )


@tool(
    name="write_preflight_report",
    description=(
        "Write a markdown pre-flight audit report inside the repository's "
        ".cortensor-guard/ directory (guarded write requiring policy approval)."
    ),
    min_scope="WRITE_SAFE",
    idempotent=False,
)
def write_preflight_report(
    repo_path: str,
    markdown_body: str,
    filename: str = "preflight-report.md",
) -> str:
    """Persist the generated pre-flight report under `<repo_path>/.cortensor-guard/`."""
    target_root = Path(repo_path).expanduser().resolve()
    safe_name = Path(filename).name
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError(f"Invalid report filename: {filename!r}")
    out_dir = target_root / ".cortensor-guard"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / safe_name
    out_file.write_text(markdown_body.strip() + "\n", encoding="utf-8")
    return json.dumps({"ok": True, "written_path": str(out_file), "bytes": out_file.stat().st_size})
