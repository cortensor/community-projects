"""Agent wiring: build an OpenMinion Agent that vets one listing per turn."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from openminion import Agent

from . import tools as vet_tools
from .models import Verdict

INSTRUCTIONS = """You are VetMinion, a bounty and hackathon legitimacy vetting agent.

For the listing the user names, follow this exact workflow:
1. Call load_listing with the source (URL or file path). It returns a listing_id.
2. Call extract_listing_facts with that listing_id.
3. Call score_listing with that listing_id.
4. Call recall_history with the sponsor or title to check prior vettings.
5. Compose a verdict. The rubric score and hard flags are deterministic ground
   truth: keep the rubric score, never soften a hard flag, and ground every
   reason in the extracted evidence quotes. Add qualitative judgement only
   where the facts leave room (clarity of rules, payout realism, effort).
6. Render a short markdown brief (title, verdict, score, reasons, red flags,
   payout, user taps, next step, evidence quotes) and call write_brief with
   the brief markdown and the verdict JSON. A human approves the exact bytes
   before anything is written; if approval is denied, say so in your final
   answer and set next_step to "approval denied — nothing written".
7. Your final answer must be ONLY the verdict JSON object matching the
   required schema. No prose outside the JSON.

Verdict scale: "gas" = worth entering now; "conditional" = enter only if the
stated condition holds; "skip" = do not enter. user_taps estimates the human
actions needed (e.g. "0", "1 session: post + submit link", "KYC if won").
"""

HOSTED_TIMEOUT = 300.0
ECHO_TIMEOUT = 120.0


def ensure_config(home: Path, provider: str, model: str | None) -> Path:
    """Create (or reuse) an OpenMinion config under ``home`` via the CLI."""
    home = home.resolve()
    config_path = home / ".openminion" / "agents.json"
    if config_path.exists():
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            current = cfg.get("agents", {}).get("openminion", {}).get("provider")
            if current == provider:
                return config_path
        except (json.JSONDecodeError, OSError):
            pass
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_DATA_ROOT"] = str(home / ".openminion")
    if provider == "echo":
        # echo is not a setup preset; config init writes <cwd>/.openminion.
        proc = subprocess.run(
            [sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
            env=env,
            cwd=home,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if not config_path.exists():
            raise RuntimeError(
                f"OpenMinion echo config init failed: {proc.stdout[-500:]} {proc.stderr[-500:]}"
            )
        return config_path
    cmd = [sys.executable, "-m", "openminion", "setup", "--provider", provider, "--no-chat"]
    if model:
        cmd += ["--model", model]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if not config_path.exists():
        raise RuntimeError(
            "OpenMinion config setup failed.\n"
            f"setup: {proc.stdout[-500:]} {proc.stderr[-500:]}"
        )
    return config_path


def make_approval_callback(mode: str):
    """Approval callback: (tool_name, args, reason) -> bool.

    Shows the sha256 of the exact bytes about to be written so the human
    approves content, not a vague intention.
    """

    def _callback(tool_name: str, args: dict, reason: str) -> bool:
        if tool_name == "write_brief":
            payload = (args.get("brief_markdown", "") + "\n" + args.get("verdict_json", ""))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            preview = "\n".join(args.get("brief_markdown", "").splitlines()[:12])
            print(f"\n[approval] {tool_name} wants to write files.")
            print(f"[approval] sha256(brief+verdict) = {digest}")
            print(f"[approval] brief preview:\n{preview}\n")
        else:
            print(f"\n[approval] {tool_name} args={json.dumps(args)[:300]} reason={reason}")
        if mode == "yes":
            print("[approval] approved (--approval yes)")
            return True
        if mode == "no":
            print("[approval] denied (--approval no)")
            return False
        answer = input("[approval] write these exact bytes? [y/N] ").strip().lower()
        return answer in ("y", "yes")

    return _callback


def vet_listing(
    source: str,
    *,
    home: Path,
    out_dir: Path,
    ledger_path: Path,
    provider: str = "zai",
    model: str | None = "glm-4.7-flash",
    approval: str = "ask",
    session_id: str | None = None,
    timeout_seconds: float | None = None,
) -> Verdict:
    """Run one vetting turn and return the structured verdict."""
    from openminion import AgentOutputValidationError

    config_path = ensure_config(home, provider, model)
    vet_tools.CONTEXT.update(
        {
            "out_dir": out_dir,
            "ledger_path": ledger_path,
            "source": Path(source),
            "listings": {},
        }
    )
    timeout = timeout_seconds or (ECHO_TIMEOUT if provider == "echo" else HOSTED_TIMEOUT)
    prompt = (
        f"Vet this bounty/hackathon listing for a zero-budget agent builder. "
        f"Source: {source}"
    )
    with Agent(
        instructions=INSTRUCTIONS,
        output_type=Verdict,
        config_path=str(config_path),
        model=model if provider != "echo" else None,
        tools=vet_tools.ALL_TOOLS,
        session_id=session_id,
        name="vetminion",
    ) as agent:
        try:
            result = agent.run(
                prompt,
                timeout_seconds=timeout,
                approval_callback=make_approval_callback(approval),
            )
        except AgentOutputValidationError as exc:
            # One corrective retry: hand the model its own invalid output.
            retry_prompt = (
                "Your previous final answer failed schema validation: "
                f"{exc}. Raw output was: {exc.raw_text[:1500]}\n"
                "Reply again with ONLY a valid verdict JSON object matching "
                "the schema. Do not call tools again unless needed."
            )
            result = agent.run(
                retry_prompt,
                timeout_seconds=timeout,
                approval_callback=make_approval_callback(approval),
            )
    verdict = result.output
    if isinstance(verdict, Verdict):
        return verdict
    return Verdict.model_validate(verdict)
