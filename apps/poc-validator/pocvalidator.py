"""PoC Validator — thin prototype (Cortensor Hackathon #5).

An OpenMinion agent that checks whether a vulnerability report's proof of
concept actually reproduces the claimed effect. The model reads the report
and the PoC, then proposes a verdict; running the PoC is an approval-gated
tool (untrusted code never runs without the operator). The app layer — not
the model — decides CONFIRMED vs NOT CONFIRMED by checking whether the
PoC's observed output contains the expected effect.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel, field_validator

from openminion import Agent, ProviderError, TurnTimeoutError, tool

RESULT_FILE = "poc-result.json"


class Verdict(BaseModel):
    claim: str
    expected_effect: str
    severity: str
    verdict: str

    @field_validator("severity")
    @classmethod
    def _severity(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("critical", "high", "medium", "low", "info"):
            raise ValueError("severity must be critical/high/medium/low/info")
        return v

    @field_validator("verdict")
    @classmethod
    def _verdict(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("confirmed", "not confirmed"):
            raise ValueError("verdict must be confirmed/not confirmed")
        return v


def parse_verdict(raw_text: str) -> Verdict:
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in model output")
    return Verdict(**json.loads(match.group(0)))


def fallback_verdict(report_text: str, observed: str) -> Verdict:
    """Deterministic fallback when the model ran the PoC but its final
    verdict is not parseable JSON.

    Reports may declare the exact success marker with a line such as
    ``**Expected marker:** `REFLECTED```. The fallback never invents a
    result: without both a declared marker and observed PoC output it
    raises, and the app-layer check still decides from observation.
    """
    marker_match = re.search(
        r"Expected marker:\*\*\s*`([^`]+)`", report_text, re.IGNORECASE
    )
    if not marker_match or not observed:
        raise ValueError("no declared expected marker or no PoC output")
    marker = marker_match.group(1).strip()
    severity_match = re.search(
        r"Suggested severity:\*\*\s*(critical|high|medium|low|info)",
        report_text,
        re.IGNORECASE,
    )
    claim_match = re.search(r"\*\*Claim:\*\*\s*(.+)", report_text)
    return Verdict(
        claim=(claim_match.group(1).strip() if claim_match else "PoC claim"),
        expected_effect=marker,
        severity=severity_match.group(1).lower() if severity_match else "info",
        verdict=(
            "confirmed"
            if marker in {line.strip() for line in observed.splitlines()}
            else "not confirmed"
        ),
    )


def make_tools(work_dir: Path, target: str):
    """read_file (read-only) + run_poc (approval-gated, sandboxed-ish:
    subprocess, 30s timeout, localhost target only)."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_file(path: str) -> str:
        """Read a text file (report or PoC) by path."""
        p = Path(path)
        if not p.is_file():
            return f"error: no such file: {path}"
        return p.read_text()[:6000]

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def run_poc(poc_path: str) -> str:
        """Run a PoC script against the target and return its output.
        Requires operator approval. The PoC runs with a 30s timeout."""
        result_path = work_dir / RESULT_FILE
        try:
            proc = subprocess.run(
                [sys.executable, poc_path, target],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=work_dir,
            )
            output = (proc.stdout + proc.stderr)[-3000:]
        except subprocess.TimeoutExpired:
            output = "TIMEOUT after 30s"
            proc = None
        result_path.write_text(json.dumps(
            {"output": output, "returncode": proc.returncode if proc else -1}
        ))
        return output

    return read_file, run_poc


def validate(report_path: Path, poc_path: Path, target: str, session_id: str,
             approve: callable) -> dict:
    """One validation run. Returns a result dict for the CLI."""
    work_dir = poc_path.parent
    read_file, run_poc = make_tools(work_dir, target)
    instructions = (
        "Validate a local demo bug report. Steps: 1) read_file the report, "
        "2) read_file the PoC, 3) run_poc with the PoC path, "
        "4) reply JSON only with keys claim, expected_effect (exact marker "
        "line printed if real), severity, verdict (confirmed or not confirmed)."
    )
    # Never let a previous run's observation decide this run.
    stale_result = work_dir / RESULT_FILE
    if stale_result.exists():
        stale_result.unlink()
    try:
        with Agent(
            instructions=instructions,
            tools=[read_file, run_poc],
            forced_tools=["read_file"],
            session_id=session_id,
        ) as agent:
            result = agent.run(
                f"Validate report {report_path} with PoC {poc_path} "
                f"against target {target}.",
                timeout_seconds=600,
                approval_callback=approve,
            )
            result_file = work_dir / RESULT_FILE
            observed = ""
            if result_file.exists():
                observed = json.loads(result_file.read_text()).get("output", "")
            used_fallback = False
            try:
                verdict = parse_verdict(result.text)
            except ValueError:
                # A real model run happened and the approval-gated PoC
                # produced output; do not throw that evidence away just
                # because the final prose was not JSON.
                verdict = fallback_verdict(report_path.read_text(), observed)
                used_fallback = True
            # The app layer decides from observation alone: the bug is
            # confirmed iff the expected effect appears in the PoC output.
            # The model's verdict is a proposal the app can override.
            # Exact line match: a substring check would wrongly confirm
            # "REFLECTED" from the negative output "NOT REFLECTED".
            app_check = (
                "CONFIRMED"
                if verdict.expected_effect
                in {line.strip() for line in observed.splitlines()}
                else "NOT CONFIRMED"
            )
            model_agrees = (app_check == "CONFIRMED") == (
                verdict.verdict == "confirmed"
            )
            return {
                "ok": True,
                "verdict": verdict,
                "observed": observed,
                "app_check": app_check,
                "model_agrees": model_agrees,
                "used_fallback": used_fallback,
                "text": result.text,
            }
    except ProviderError as exc:
        return {"ok": False, "error": f"provider failed: {exc.code}: {exc.message}"}
    except TurnTimeoutError:
        return {"ok": False, "error": "turn timed out"}
    except ValueError as exc:
        return {"ok": False, "error": f"unparseable verdict: {exc}"}
