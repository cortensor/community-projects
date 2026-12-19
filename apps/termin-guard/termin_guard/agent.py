"""OpenMinion 0.1.27 agent wiring for TerminGuard.

Building blocks exercised: Agent execution, providers (zero-key
OpenAI-compatible Pollinations by default, native Cortensor switchable),
@tool with READ_ONLY vs dangerous classification, approval_callback
gating the report write, durable sessions (session_id + resume).
"""
from __future__ import annotations
import os
from pathlib import Path

from openminion import Agent, tool
from openminion.api import APIRuntime
from openminion.base.config.core import AgentProfileConfig, OpenMinionConfig
from openminion.base.config.providers import (
    CortensorProviderConfig, OpenAIProviderConfig, ProvidersConfig)

from .core import evaluate_json

OUTBOX = Path("outbox")

@tool(min_scope="READ_ONLY", idempotent=True,
      description="Evaluate a termin (progress-payment) claim. Input: JSON string with "
                  "schedule[{name,weight_pct,evidence_required}], milestone, "
                  "claimed_pct, evidence[]. Returns JSON verdict with payable %. "
                  "Deterministic: this tool, not the model, decides the money.")
def check_termin_claim(payload_json: str) -> str:
    return evaluate_json(payload_json)

@tool(dangerous=True,
      description="Write the final claim report to outbox/report.md. "
                  "Approval-gated: never call without the verdict from check_termin_claim.")
def write_claim_report(report_markdown: str) -> str:
    OUTBOX.mkdir(exist_ok=True)
    p = OUTBOX / "report.md"
    p.write_text(report_markdown, encoding="utf-8")
    return f"wrote {p} ({len(report_markdown)} chars)"

def build_config(provider: str = "pollinations") -> OpenMinionConfig:
    if provider == "cortensor":
        providers = ProvidersConfig(cortensor=CortensorProviderConfig(
            api_key=os.environ.get("CORTENSOR_API_KEY", "")))
        key = "cortensor"
    else:  # zero-key real model, OpenAI-compatible
        providers = ProvidersConfig(openai=OpenAIProviderConfig(
            model=os.environ.get("POLLINATIONS_MODEL", "openai-fast"),
            base_url=os.environ.get("POLLINATIONS_BASE_URL", "https://text.pollinations.ai/openai"),
            api_key=os.environ.get("POLLINATIONS_API_KEY", "pollinations-public-free"),
            timeout_seconds=180, tool_call_strategy="fallback"))
        key = "openai"
    return OpenMinionConfig(
        default_agent="termin-guard",
        agents={"termin-guard": AgentProfileConfig(
            name="termin-guard", provider=key,
            role="progress-payment claim checker for small architects",
            system_prompt=(
                "You check Indonesian termin (progress payment) claims for a small "
                "architect. ALWAYS call check_termin_claim first and quote its "
                "payable_pct_of_contract and decision exactly; never invent numbers. "
                "Explain missing evidence in plain language, then call "
                "write_claim_report with a short markdown report."))},
        providers=providers)

def run_agent(prompt: str, provider: str = "pollinations",
              session_id: str | None = None, approve_writes: bool = False):
    cfg = build_config(provider)
    home = Path(".termin-guard-home"); data = Path(".termin-guard-data")
    rt = APIRuntime.from_config(config=cfg, home_root=home, data_root=data)
    agent = Agent(runtime=rt, agent_id="termin-guard",
                  tools=[check_termin_claim, write_claim_report])
    return agent.run(prompt, session_id=session_id, resume=bool(session_id), timeout_seconds=1200,
                     approval_callback=lambda *_a, **_k: approve_writes)
