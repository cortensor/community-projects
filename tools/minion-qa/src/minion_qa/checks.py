"""Deterministic local and GitHub QA inspection primitives."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from .ledger import QALedger
from .schemas import ProviderProbeResult

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("github_pat", re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("openai_sk", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
    ("evm_privkey_hex", re.compile(r"(?<![A-Za-z0-9])0x[0-9a-fA-F]{64}(?![A-Za-z0-9])")),
    (
        "hardcoded_api_key_assign",
        re.compile(
            r"""(?:API_KEY|SECRET_KEY|PRIVATE_KEY|WORKERS_API_TOKEN)\s*[:=]\s*["']([A-Za-z0-9_\-!/+=]{16,})["']"""
        ),
    ),
]

_SYNTHETIC_MARKERS = (
    "your_api_key",
    "example",
    "redacted",
    "placeholder",
    "dummy",
    "fake",
    "mock",
    "sample",
    "deadbeef",
    "00000000",
    "11111111",
    "xxxxxxxx",
    "sk-test",
    "test-key",
    "test_key",
    "ghp_test",
)

_IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".minion_qa_state",
    "dist",
    "build",
}


def is_github_repo_target(target: str) -> str | None:
    raw = target.strip()
    if raw.startswith("https://github.com/"):
        parts = raw.removeprefix("https://github.com/").strip("/").split("/")
        if len(parts) >= 2:
            return f"{parts[0]}/{parts[1].removesuffix('.git')}"
    if "/" in raw and not Path(raw).exists() and not raw.startswith((".", "/", "~")):
        parts = raw.split("/")
        if len(parts) == 2 and all(parts):
            return raw
    return None


def _github_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "minion-qa/0.1.0"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def inspect_project_manifest(target: str) -> dict[str, Any]:
    """Inspect project packaging, documentation, and Cortensor layout readiness."""
    gh_repo = is_github_repo_target(target)
    if gh_repo:
        return _inspect_github_manifest(gh_repo)

    root = Path(target).expanduser().resolve()
    if not root.exists():
        return {"ok": False, "error": f"Path does not exist: {root}"}

    top_files = sorted(p.name for p in root.iterdir())
    py_files = [
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if not any(part in _IGNORED_DIRS for part in p.parts)
    ]
    test_files = [
        p for p in py_files if "test" in Path(p).name.lower() or p.startswith("tests/")
    ]

    has_readme = any(f.lower().startswith("readme") for f in top_files)
    has_license = any(f.lower().startswith("license") for f in top_files)
    has_env_example = ".env.example" in top_files
    has_packaging = any(
        f in top_files for f in ("pyproject.toml", "requirements.txt", "package.json")
    )
    has_cortensor_meta = all(
        f in top_files for f in ("PROJECTS.yml", "STATUS.md", "RELEASE.md")
    )

    projects_yml_valid = None
    if "PROJECTS.yml" in top_files:
        try:
            loaded = yaml.safe_load((root / "PROJECTS.yml").read_text(encoding="utf-8"))
            projects_yml_valid = bool(loaded)
        except Exception:
            projects_yml_valid = False

    uses_openminion = False
    for rel in py_files[:60]:
        try:
            content = (root / rel).read_text(encoding="utf-8", errors="ignore")
            if "openminion" in content:
                uses_openminion = True
                break
        except OSError:
            pass

    return {
        "ok": True,
        "mode": "local",
        "target": str(root),
        "top_level_count": len(top_files),
        "python_file_count": len(py_files),
        "test_file_count": len(test_files),
        "has_readme": has_readme,
        "has_license": has_license,
        "has_env_example": has_env_example,
        "has_packaging": has_packaging,
        "has_cortensor_meta": has_cortensor_meta,
        "projects_yml_valid": projects_yml_valid,
        "uses_openminion_imports": uses_openminion,
        "sample_files": top_files[:20],
    }


def _inspect_github_manifest(repo: str) -> dict[str, Any]:
    headers = _github_headers()
    try:
        with httpx.Client(timeout=15.0, headers=headers) as client:
            repo_resp = client.get(f"https://api.github.com/repos/{repo}")
            if repo_resp.status_code != 200:
                return {
                    "ok": False,
                    "error": f"GitHub repo lookup failed ({repo_resp.status_code})",
                }
            meta = repo_resp.json()
            contents_resp = client.get(f"https://api.github.com/repos/{repo}/contents")
            names = (
                sorted(item["name"] for item in contents_resp.json())
                if contents_resp.status_code == 200 and isinstance(contents_resp.json(), list)
                else []
            )
    except Exception as exc:
        return {"ok": False, "error": f"GitHub request error: {exc}"}

    return {
        "ok": True,
        "mode": "github",
        "target": repo,
        "default_branch": meta.get("default_branch"),
        "stars": meta.get("stargazers_count"),
        "open_issues": meta.get("open_issues_count"),
        "license": (meta.get("license") or {}).get("spdx_id"),
        "has_readme": any(n.lower().startswith("readme") for n in names),
        "has_license": any(n.lower().startswith("license") for n in names) or bool(meta.get("license")),
        "has_env_example": ".env.example" in names,
        "has_packaging": any(
            n in names for n in ("pyproject.toml", "requirements.txt", "package.json")
        ),
        "has_cortensor_meta": all(n in names for n in ("PROJECTS.yml", "STATUS.md", "RELEASE.md")),
        "sample_files": names[:20],
    }


def _is_test_or_fixture_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    parts = norm.split("/")
    return (
        "tests" in parts
        or "test" in parts
        or "fixtures" in parts
        or Path(norm).name.startswith("test_")
    )


def scan_secret_hygiene(target: str) -> dict[str, Any]:
    """Scan local repository files for accidental hardcoded keys or tracked runtime state."""
    gh_repo = is_github_repo_target(target)
    if gh_repo:
        return {
            "ok": True,
            "mode": "github",
            "findings": [],
            "note": "Remote GitHub secret scan skips deep file scan; clone locally for full audit.",
        }

    root = Path(target).expanduser().resolve()
    if not root.exists():
        return {"ok": False, "error": f"Path does not exist: {root}"}

    findings: list[dict[str, str]] = []
    tracked_env = root / ".env"
    if tracked_env.exists():
        findings.append(
            {
                "severity": "warning",
                "file": ".env",
                "rule": "dotenv_present",
                "detail": "Local .env file exists; confirm it is gitignored before committing.",
            }
        )

    agents_json = root / ".openminion" / "agents.json"
    if agents_json.exists():
        try:
            raw = agents_json.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            for pname, pcfg in (parsed.get("providers") or {}).items():
                if isinstance(pcfg, dict) and str(pcfg.get("api_key") or "").strip():
                    findings.append(
                        {
                            "severity": "critical",
                            "file": ".openminion/agents.json",
                            "rule": "inline_provider_api_key",
                            "detail": f"Inline api_key stored under providers.{pname}; use api_key_env instead.",
                        }
                    )
        except Exception:
            pass

    scanned_files = 0
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _IGNORED_DIRS or part == ".openminion" for part in path.parts):
            continue
        if path.suffix.lower() in {".png", ".jpg", ".mp4", ".db", ".sqlite", ".gz", ".zip"}:
            continue
        if path.stat().st_size > 250_000:
            continue
        scanned_files += 1
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = str(path.relative_to(root))
        in_test_file = _is_test_or_fixture_path(rel)
        for rule_name, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(text):
                snippet = match.group(0)
                win_start = max(0, text.rfind("\n", 0, max(0, match.start() - 80)))
                win_end = text.find("\n", min(len(text), match.end() + 40))
                line_ctx = text[win_start : (len(text) if win_end == -1 else win_end)].lower()
                if any(marker in snippet.lower() or marker in line_ctx for marker in _SYNTHETIC_MARKERS):
                    continue
                if rule_name == "evm_privkey_hex":
                    hex_body = snippet[2:].lower()
                    if len(set(hex_body)) <= 4 or any(
                        kw in line_ctx for kw in ("eip1967", "slot", "keccak", "bytes32", "topic", "digest", "hash")
                    ):
                        continue
                if in_test_file:
                    # Synthetic fixtures inside tests/ are common; skip unless non-test code.
                    continue
                findings.append(
                    {
                        "severity": "critical",
                        "file": rel,
                        "rule": rule_name,
                        "detail": f"Potential secret pattern matched ({snippet[:6]}...)",
                    }
                )
                break

    return {
        "ok": True,
        "mode": "local",
        "scanned_files": scanned_files,
        "finding_count": len(findings),
        "findings": findings[:20],
    }


def probe_provider_config(config_path: str | None = None) -> ProviderProbeResult:
    """Inspect agents.json safely and perform a zero-token reachability probe."""
    candidates = []
    if config_path:
        candidates.append(Path(config_path).expanduser())
    else:
        candidates.extend(
            [
                Path.cwd() / ".openminion" / "agents.json",
                Path.home() / ".openminion" / "agents.json",
            ]
        )

    chosen = next((p for p in candidates if p.exists()), None)
    if chosen is None:
        return ProviderProbeResult(
            agent_id="openminion",
            provider="none",
            model="none",
            base_url="",
            api_key_env="",
            api_key_present=False,
            reachable=False,
            detail="No agents.json found; run `openminion setup` first.",
        )

    cfg = json.loads(chosen.read_text(encoding="utf-8"))
    agent_id = str(cfg.get("default_agent_id") or cfg.get("default_agent") or "openminion")
    agent_cfg = (cfg.get("agents") or {}).get(agent_id, {})
    provider = str(agent_cfg.get("provider") or "openai")
    pcfg = (cfg.get("providers") or {}).get(provider, {})
    model = str(agent_cfg.get("model") or pcfg.get("model") or "")
    base_url = str(agent_cfg.get("base_url") or pcfg.get("base_url") or "").rstrip("/")
    api_key_env = str(pcfg.get("api_key_env") or "")
    inline_key = str(pcfg.get("api_key") or "").strip()
    env_key = os.environ.get(api_key_env, "").strip() if api_key_env else ""
    key = inline_key or env_key

    if not base_url:
        return ProviderProbeResult(
            agent_id=agent_id,
            provider=provider,
            model=model,
            base_url="",
            api_key_env=api_key_env,
            api_key_present=bool(key),
            reachable=False,
            detail="Missing base_url in provider config.",
        )

    probe_url = (
        f"{base_url.rsplit('/api/', 1)[0]}/status"
        if provider == "cortensor"
        else f"{base_url}/models"
    )
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    is_local = "127.0.0.1" in base_url or "localhost" in base_url
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=8.0, trust_env=not is_local) as client:
            resp = client.get(probe_url, headers=headers)
        latency = int((time.perf_counter() - started) * 1000)
        reachable = resp.status_code < 500
        return ProviderProbeResult(
            agent_id=agent_id,
            provider=provider,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            api_key_present=bool(key),
            reachable=reachable,
            http_status=resp.status_code,
            latency_ms=latency,
            detail=f"GET {probe_url} -> HTTP {resp.status_code}",
        )
    except Exception as exc:
        return ProviderProbeResult(
            agent_id=agent_id,
            provider=provider,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            api_key_present=bool(key),
            reachable=False,
            detail=f"Probe failed: {exc}",
        )


def run_bounded_qa_checks(target: str, timeout_seconds: int = 30) -> dict[str, Any]:
    """Execute bounded Python syntax + smoke/pytest checks in a subprocess."""
    if is_github_repo_target(target):
        return {
            "ok": False,
            "skipped": True,
            "reason": "Test execution is only supported for local workspace paths.",
        }
    root = Path(target).expanduser().resolve()
    if not root.exists():
        return {"ok": False, "error": f"Path does not exist: {root}"}

    results: dict[str, Any] = {"ok": True, "target": str(root), "steps": []}

    compile_cmd = [sys.executable, "-m", "compileall", "-q", "."]
    try:
        c_proc = subprocess.run(
            compile_cmd,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        results["steps"].append(
            {
                "name": "python_compileall",
                "exit_code": c_proc.returncode,
                "passed": c_proc.returncode == 0,
                "output": (c_proc.stdout + c_proc.stderr).strip()[:600],
            }
        )
        if c_proc.returncode != 0:
            results["ok"] = False
    except subprocess.TimeoutExpired:
        results["ok"] = False
        results["steps"].append({"name": "python_compileall", "passed": False, "error": "timeout"})

    smoke = root / "smoke_test.py"
    tests_dir = root / "tests"
    if smoke.exists():
        cmd = [sys.executable, str(smoke)]
        step_name = "smoke_test"
    elif tests_dir.exists():
        if importlib.util.find_spec("pytest") is not None:
            cmd = [sys.executable, "-m", "pytest", "-q"]
            step_name = "pytest"
        else:
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]
            step_name = "unittest"
    else:
        cmd = None
        step_name = ""

    if cmd:
        try:
            t_proc = subprocess.run(
                cmd,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            results["steps"].append(
                {
                    "name": step_name,
                    "exit_code": t_proc.returncode,
                    "passed": t_proc.returncode == 0,
                    "output": (t_proc.stdout + t_proc.stderr).strip()[-1000:],
                }
            )
            if t_proc.returncode != 0:
                results["ok"] = False
        except subprocess.TimeoutExpired:
            results["ok"] = False
            results["steps"].append({"name": step_name, "passed": False, "error": "timeout"})

    return results


def compare_with_previous_qa_run(target: str, db_path: str = ".minion_qa_state/ledger.db") -> dict[str, Any]:
    """Compare target against its latest recorded run in the application QA ledger."""
    norm_target = is_github_repo_target(target) or str(Path(target).expanduser().resolve())
    ledger = QALedger(db_path)
    prev = ledger.get_latest_for_target(norm_target)
    if prev is None:
        return {
            "has_previous": False,
            "target": norm_target,
            "note": "No previous QA run recorded for this target.",
        }
    return {
        "has_previous": True,
        "target": norm_target,
        "previous_request_id": prev.request_id,
        "previous_verdict": prev.verdict,
        "previous_score": prev.score,
        "previous_blockers": prev.blockers,
        "previous_session_id": prev.openminion_session_id,
        "previous_created_at": prev.created_at,
    }
