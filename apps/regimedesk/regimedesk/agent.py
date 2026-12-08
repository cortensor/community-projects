"""RegimeDesk agent wiring on the OpenMinion 0.1.25 Python SDK.

Workflow (three phases, one durable session):

  1. Draft   — main Agent (forced first tool) fetches live CoinMarketCap
               data, classifies the regime, recalls prior briefings, and
               returns a typed draft ``RegimeBriefing``.
  2. Skeptic — a bounded ``subagent`` child challenges the draft from the
               same evidence and returns a typed ``SkepticNote``.
  3. Finalize— the main Agent (same session) incorporates the skeptic
               note, calls the approval-gated ``save_briefing`` write tool,
               and returns the final typed briefing.

Building blocks exercised: decorated tools with risk scopes, forced
tools, sessions + per-request continuity, typed output, approval
callbacks, bounded delegation, run_stream progress events, provider /
timeout / validation error handling, and run diagnostics (stats).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from . import cmc, regime, store, tools
from .render import render_markdown
from .schemas import RegimeBriefing, SkepticNote
from .scripted_model import FINALIZE_MARKER, MODEL_NAME, SKEPTIC_MARKER, start_server

MAIN_INSTRUCTIONS = """You are RegimeDesk, a market-regime research agent.

Workflow for a briefing draft:
1. Call fetch_global_metrics.
2. Call fetch_breadth with limit 100.
3. Call classify_regime, passing the two tool outputs unchanged.
4. Call recall_briefings with limit 3.
5. Return the draft briefing as JSON matching the RegimeBriefing schema,
   with skeptic_summary and desk_response marked pending and saved=false.

Hard rules:
- Never invent numbers. Every figure must come from a tool output.
- Pass tool JSON outputs to classify_regime unchanged.
- If a fetch tool fails, stop and say the data is unavailable; do not
  fabricate a verdict.
- Set saved=true only after save_briefing confirms success.
- The final answer must be valid JSON for the RegimeBriefing schema.
"""

SKEPTIC_INSTRUCTIONS = """You are the RegimeDesk skeptic. Your job is to challenge a draft
market-regime call using only the evidence provided. Return JSON matching
the SkepticNote schema: the strongest counter-case, the weakest signal,
one concrete flip trigger, and your confidence in the counter-case.
Do not invent numbers beyond the evidence given."""

PHASE1_PROMPT = (
    "Produce today's market-regime briefing draft. Follow your workflow: "
    "fetch global metrics, fetch breadth, classify the regime, recall "
    "previous briefings, then return the draft briefing JSON."
)


@dataclass
class RunReport:
    briefing: dict[str, Any]
    verdict: dict[str, Any]
    markdown: str
    session_id: str
    provider_label: str
    approvals: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    events_seen: int = 0
    fallback_used: bool = False
    saved_path: str = ""
    skeptic_error: str = ""
    approval_denied: bool = False


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

def _fix_no_proxy() -> None:
    """Keep localhost out of any proxy path.

    Observed in the wild: a NO_PROXY value containing bracketed IPv6
    entries (e.g. ``[::1]``) makes the SDK's HTTP layer raise
    ``InvalidURL: Invalid port: ':1]'`` for local endpoints. Pinning a
    clean localhost bypass avoids it in both offline and live modes.
    """
    for key in ("NO_PROXY", "no_proxy"):
        current = os.environ.get(key, "")
        entries = [e.strip() for e in current.split(",") if e.strip()]
        cleaned = [e for e in entries if "[" not in e and "]" not in e]
        for host in ("127.0.0.1", "localhost"):
            if host not in cleaned:
                cleaned.append(host)
        os.environ[key] = ",".join(cleaned)


def ensure_config(
    project_dir: Path,
    *,
    provider: str,
    model: str,
    base_url: str | None = None,
    api_key: str | None = None,
    api_key_env: str | None = None,
) -> Path:
    """Create (once) and patch the project OpenMinion config."""
    config_dir = project_dir / ".openminion"
    config_path = config_dir / "agents.json"
    if not config_path.exists():
        config_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "openminion",
                "config",
                "init",
                "--provider",
                "echo",
                "--force",
            ],
            cwd=str(project_dir),
            check=True,
            capture_output=True,
            text=True,
        )
    config = json.loads(config_path.read_text(encoding="utf-8"))
    agents = config.setdefault("agents", {})
    agent_cfg = agents.setdefault("openminion", {"name": "openminion"})
    agent_cfg["provider"] = provider
    providers = config.setdefault("providers", {})
    provider_cfg = providers.setdefault(provider, {})
    provider_cfg["model"] = model
    # Slow providers need a per-request budget above the SDK default:
    # local Ollama on modest CPUs and the (documented slow) Cortensor
    # Portal both exceed short provider timeouts mid-turn.
    provider_cfg.setdefault(
        "timeout_seconds", {"ollama": 900, "cortensor-portal": 600}.get(provider, 300)
    )
    if base_url:
        provider_cfg["base_url"] = base_url
    if api_key is not None:
        provider_cfg["api_key"] = api_key
    if api_key_env:
        provider_cfg["api_key_env"] = api_key_env
    config_path.write_text(json.dumps(config, indent=1), encoding="utf-8")
    return config_path


# --------------------------------------------------------------------------
# Approval handling
# --------------------------------------------------------------------------

ApprovalDecider = Callable[[str, dict[str, Any], str], bool]


def make_approval_callback(
    mode: str, log: list[dict[str, Any]]
) -> ApprovalDecider:
    """mode: 'yes' | 'no' | 'ask' (interactive terminal prompt)."""

    def callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if mode == "yes":
            decision = True
        elif mode == "no":
            decision = False
        else:
            print(f"\n[approval] Tool '{tool_name}' wants to run.")
            preview = json.dumps(args)[:300]
            print(f"[approval] Args: {preview}")
            answer = input("[approval] Allow this exact action? [y/N] ").strip().lower()
            decision = answer in {"y", "yes"}
        log.append(
            {"tool": tool_name, "approval_id": approval_id, "approved": decision}
        )
        return decision

    return callback


# --------------------------------------------------------------------------
# Deterministic fallback (model output invalid -> render from evidence)
# --------------------------------------------------------------------------

def _fallback_briefing(store_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    metrics = cmc.fetch_global_metrics()
    breadth = regime.compute_breadth(cmc.fetch_listings(limit=100))
    verdict = regime.classify(metrics, breadth)
    previous = store.read_briefings(limit=3, store_dir=store_dir)
    from .scripted_model import compose_briefing, compose_skeptic_note

    skeptic = compose_skeptic_note(verdict.to_dict())
    briefing = compose_briefing(
        metrics.to_dict(),
        breadth.to_dict(),
        verdict.to_dict(),
        previous,
        skeptic=skeptic,
        saved=False,
    )
    return briefing, verdict.to_dict()


# --------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------

def run_briefing(
    *,
    project_dir: Path,
    store_dir: Path,
    provider: str = "scripted",
    model: str = MODEL_NAME,
    session_id: str = "regimedesk-daily",
    approval_mode: str = "ask",
    timeout_seconds: float = 240.0,
    progress: Callable[[str], None] | None = None,
) -> RunReport:
    """Run the full three-phase briefing workflow.

    provider="scripted" starts the local deterministic endpoint (offline,
    $0). Any other provider name is an OpenMinion preset (cortensor-portal,
    openrouter, zai, ollama, openai, ...) configured via ensure_config;
    credentials come from the environment.
    """
    _fix_no_proxy()
    tools.configure(store_dir)
    store_dir.mkdir(parents=True, exist_ok=True)

    server = None
    if provider == "scripted":
        server, port = start_server(0)
        config_path = ensure_config(
            project_dir,
            provider="openai",
            model=MODEL_NAME,
            base_url=f"http://127.0.0.1:{port}/v1",
            api_key="local-scripted",
        )
        provider_label = f"scripted local model ({MODEL_NAME}) via openai provider"
    else:
        config_path = ensure_config(project_dir, provider=provider, model=model)
        provider_label = f"{provider}:{model}"

    approvals: list[dict[str, Any]] = []
    approval_callback = make_approval_callback(approval_mode, approvals)
    events_seen = 0
    skeptic_error = ""

    def on_delta(event: Any) -> None:
        nonlocal events_seen
        events_seen += 1
        if progress is not None:
            kind = getattr(event, "type", None) or type(event).__name__
            progress(f"[event] {kind}")

    try:
        # Phase 1 — draft with forced first tool.
        with Agent(
            instructions=MAIN_INSTRUCTIONS,
            tools=tools.ALL_TOOLS,
            forced_tools=["fetch_global_metrics"],
            output_type=RegimeBriefing,
            session_id=session_id,
            config_path=str(config_path),
            name="regimedesk",
        ) as agent:
            draft_result = agent.run_stream(
                PHASE1_PROMPT,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
                on_delta=on_delta,
            )
            draft: RegimeBriefing = draft_result.output

            # Phase 2 — bounded skeptic delegation on the same runtime.
            evidence = {
                "draft": draft.model_dump(),
            }
            skeptic_agent = subagent(
                agent,
                instructions=SKEPTIC_INSTRUCTIONS,
                output_type=SkepticNote,
                name="skeptic",
            )
            skeptic_error = ""
            try:
                skeptic_result = skeptic_agent.run(
                    f"{SKEPTIC_MARKER} Challenge this draft regime call. "
                    f"Evidence: {json.dumps(evidence)}",
                    timeout_seconds=timeout_seconds,
                    approval_callback=approval_callback,
                )
                skeptic_note: dict[str, Any] = skeptic_result.output.model_dump()
            except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
                skeptic_note = {"unavailable": True}
                skeptic_error = f"{type(exc).__name__}: {exc}"
                raw_text = getattr(exc, "raw_text", None)
                if raw_text:
                    skeptic_error += f" | raw_text={str(raw_text)[:500]}"
                details = getattr(exc, "details", None)
                if details:
                    skeptic_error += f" | details={details}"

        # Phase 3 — finalize in the same session; save is approval-gated.
        with Agent(
            instructions=MAIN_INSTRUCTIONS,
            tools=tools.ALL_TOOLS,
            output_type=RegimeBriefing,
            session_id=session_id,
            config_path=str(config_path),
            name="regimedesk",
        ) as agent:
            final_result = agent.run_stream(
                f"{FINALIZE_MARKER} Skeptic note: {json.dumps(skeptic_note)} "
                "First re-run the evidence workflow for fresh numbers: "
                "fetch_global_metrics, fetch_breadth (limit 100), "
                "classify_regime (pass the two outputs unchanged), "
                "recall_briefings (limit 3). Then incorporate the skeptic "
                "note into skeptic_summary and desk_response, call "
                "save_briefing with the final briefing JSON, and return "
                "the final briefing JSON with saved set from the tool "
                "result. Copy signal_votes from the classify_regime "
                "output, one entry per signal.",
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
                on_delta=on_delta,
            )
            final: RegimeBriefing = final_result.output
            stats = dict(final_result.stats or {})
            result_session = final_result.session_id or session_id

        briefing = final.model_dump()
        # Verdict for the markdown vote table: recompute deterministically
        # from live data only if the briefing lacks vote detail; the store
        # record is the source of truth for what was saved.
        saved_records = store.read_briefings(limit=1, store_dir=store_dir)
        saved_path = str(store.store_path(store_dir)) if briefing.get("saved") else ""
        verdict = _verdict_from_briefing(briefing, saved_records)
        markdown = render_markdown(
            briefing,
            verdict=verdict,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            provider_label=provider_label,
        )
        return RunReport(
            briefing=briefing,
            verdict=verdict,
            markdown=markdown,
            session_id=result_session,
            provider_label=provider_label,
            approvals=approvals,
            stats=stats,
            events_seen=events_seen,
            saved_path=saved_path,
            skeptic_error=skeptic_error,
        )
    except AgentOutputValidationError as exc:
        # Two distinct causes land here:
        #  1. Approval denied — the runtime ends the turn with the text
        #     "openminion: Confirmation denied. The action was not run.",
        #     which is not valid typed output. Nothing was persisted.
        #  2. The model produced invalid typed output.
        # Either way, fall back to a deterministic render from live tool
        # evidence and say plainly which happened.
        raw_text = str(exc.raw_text or "")
        approval_denied = "Confirmation denied" in raw_text or any(
            not entry.get("approved", True) for entry in approvals
        )
        briefing, verdict = _fallback_briefing(store_dir)
        if approval_denied:
            briefing["saved"] = False
            briefing["what_changed"] = (
                briefing["what_changed"]
                + " Note: saving was denied at the approval gate, so this "
                "briefing was not persisted."
            )
        markdown = render_markdown(
            briefing,
            verdict=verdict,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            provider_label=provider_label + " (fallback render)",
        )
        if approval_denied:
            markdown += (
                "\n> Note: the save_briefing write was denied at the approval "
                "gate, so nothing was persisted. This briefing was rendered "
                "deterministically from live tool evidence.\n"
            )
        else:
            markdown += (
                "\n> Note: model output failed schema validation; this briefing "
                f"was rendered deterministically from tool evidence. Raw model "
                f"text (first 500 chars): {raw_text[:500]}\n"
            )
        return RunReport(
            briefing=briefing,
            verdict=verdict,
            markdown=markdown,
            session_id=session_id,
            provider_label=provider_label,
            approvals=approvals,
            events_seen=events_seen,
            fallback_used=True,
            skeptic_error=skeptic_error,
            approval_denied=approval_denied,
        )
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


def _verdict_from_briefing(
    briefing: dict[str, Any], saved_records: list[dict[str, Any]]
) -> dict[str, Any]:
    """Rebuild the vote table for rendering from the briefing's signal_votes."""
    import re

    votes = []
    pattern = re.compile(r"^([\w]+)=(-?[\d.]+)%?\s*\(([\w-]+)\)(?:\s+—\s+(.*))?$")
    for entry in briefing.get("signal_votes") or []:
        match = pattern.match(str(entry).strip())
        if match:
            votes.append(
                {
                    "signal": match.group(1),
                    "value": float(match.group(2)),
                    "unit": "%",
                    "vote": match.group(3).replace("-", "_"),
                    "reading": match.group(4) or "",
                }
            )
    return {"regime": briefing.get("regime"), "votes": votes}
