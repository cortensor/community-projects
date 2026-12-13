"""Read-only OpenMinion @tool verifying CLI claims against live --help output."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from openminion import tool

from driftguard.domain.cli_help_parser import evaluate_cli_tokens, parse_cli_help
from driftguard.domain.models import EvidenceRecord, VerdictStatus


def _build_pythonpath(repo_root: Path) -> str:
    entries: list[str] = []
    src_dir = repo_root / "src"
    if src_dir.is_dir():
        entries.append(str(src_dir))
    entries.append(str(repo_root))
    existing = os.environ.get("PYTHONPATH", "")
    if existing:
        entries.append(existing)
    return os.pathsep.join(entries)


_HELP_CACHE: dict[tuple[str, str, str], tuple[int, str, str]] = {}


def _safe_tokenize(raw: str) -> list[str]:
    try:
        tokens = shlex.split(raw, posix=True)
    except ValueError:
        tokens = raw.split()
    return [tok for tok in tokens if tok and tok != "\\"]


def _fetch_help_output(root: Path, module_name: str, sub_key: str) -> tuple[int, str, str]:
    cache_key = (str(root), module_name, sub_key)
    if cache_key in _HELP_CACHE:
        return _HELP_CACHE[cache_key]

    sub_parts = _safe_tokenize(sub_key)
    argv = [sys.executable, "-m", module_name, *sub_parts, "--help"]
    env = {**os.environ, "PYTHONPATH": _build_pythonpath(root), "PYTHONUTF8": "1"}
    try:
        proc = subprocess.run(
            argv,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            shell=False,
        )
        res = (proc.returncode, f"{proc.stdout}\n{proc.stderr}".strip(), "")
    except (OSError, subprocess.SubprocessError) as exc:
        res = (-1, "", str(exc))
    _HELP_CACHE[cache_key] = res
    return res


@tool(min_scope="READ_ONLY", idempotent=True)
def verify_cli_command(
    repo_path: str,
    module_name: str,
    subcommand_args: str,
    claimed_command: str,
    claim_id: str,
) -> str:
    """Verify claimed CLI flags against live `python -m <module> ... --help` output."""
    root = Path(repo_path).resolve()
    sub_parts = [p for p in _safe_tokenize(subcommand_args) if not p.startswith(("<", "[", "{"))]
    probe = list(sub_parts)
    returncode, help_output, err_msg = _fetch_help_output(root, module_name.strip(), " ".join(probe))
    while returncode != 0 and len(probe) > 1:
        probe.pop()
        fallback_rc, fallback_out, fallback_err = _fetch_help_output(root, module_name.strip(), " ".join(probe))
        if fallback_rc == 0 or "--help" in fallback_out or "usage:" in fallback_out.lower():
            returncode, help_output, err_msg = fallback_rc, fallback_out, fallback_err
            break
    if err_msg:
        record = EvidenceRecord(
            claim_id=claim_id,
            status=VerdictStatus.INCONCLUSIVE,
            expected=claimed_command,
            actual=f"Failed to invoke help: {err_msg}",
            verifier_tool="verify_cli_command",
        )
        return record.model_dump_json(indent=2)

    if returncode != 0 and "--help" not in help_output and "usage:" not in help_output.lower():
        record = EvidenceRecord(
            claim_id=claim_id,
            status=VerdictStatus.DRIFT,
            expected=claimed_command,
            actual=f"Help invocation exited {returncode}: {help_output[:240]}",
            verifier_tool="verify_cli_command",
        )
        return record.model_dump_json(indent=2)

    spec = parse_cli_help(help_output)
    tokens = _safe_tokenize(claimed_command)
    ok, reason = evaluate_cli_tokens(tokens, spec)
    record = EvidenceRecord(
        claim_id=claim_id,
        status=VerdictStatus.VERIFIED if ok else VerdictStatus.DRIFT,
        expected=claimed_command,
        actual=reason,
        verifier_tool="verify_cli_command",
    )
    return record.model_dump_json(indent=2)
