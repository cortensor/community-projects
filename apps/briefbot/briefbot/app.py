"""BriefBot — a bounty-brief agent built on the OpenMinion 0.1 Python SDK.

Give it a bounty / hackathon URL (or a pasted brief) and it returns a
structured verdict: prize, deadline, requirements, risks, and a
worth-building / skip call. The fetch is a deterministic tool; the
synthesis is a real model run; the output is Pydantic-validated.
"""
from __future__ import annotations

import os

# Sandbox workaround (real SDK finding — see BUILD-NOTES.md): the VM sets
# no_proxy entries like "[::1]" and "[fd8b:...::1]". httpx (used by
# OpenMinion's provider transport with trust_env=True) parses every no_proxy
# entry as a URL pattern, and bracketed IPv6 entries crash it with
# `InvalidURL: Invalid port: ':1]'` before any request is made. Dropping
# just the bracketed entries keeps localhost bypass working and leaves the
# egress proxy untouched.
for _key in ("no_proxy", "NO_PROXY"):
    _val = os.environ.get(_key)
    if _val:
        os.environ[_key] = ",".join(
            e for e in _val.split(",") if not e.strip().startswith("[")
        )

import json
import re
import sys
import urllib.request
from datetime import date, datetime
from pathlib import Path

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError, tool
from pydantic import BaseModel, Field

MODEL = "ollama:qwen2.5:1.5b"
CONFIG_PATH = str(Path(__file__).resolve().parent / "agents.json")
# 6,000 chars: enough for the brief's substance (prize, deadline, rules are
# near the top of most pages) while keeping the context small enough for a
# 1.5B local model to synthesise a valid typed output reliably.
MAX_PAGE_CHARS = 6_000


class Brief(BaseModel):
    """Structured verdict for one bounty / hackathon brief."""

    title: str = Field(description="Short title of the bounty or hackathon.")
    prize_usd: float | None = Field(
        default=None, description="Total prize pool in USD, or null if not stated."
    )
    deadline_iso: str | None = Field(
        default=None, description="Submission deadline as ISO date YYYY-MM-DD, or null."
    )
    requirements: list[str] = Field(
        default_factory=list, description="Up to 5 key requirements to enter."
    )
    risks: list[str] = Field(
        default_factory=list, description="Up to 3 risks or caveats for a builder."
    )
    verdict: str = Field(
        description="One of: worth_building, skip, needs_more_info."
    )
    summary: str = Field(description="One-sentence summary of the opportunity.")


@tool(idempotent=True)  # read-only GET: no side effects, safe without approval
def fetch_page(url: str) -> str:
    """Fetch a web page and return its readable text (max 6000 chars).

    Use this to read a bounty or hackathon page before judging it.
    """
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (BriefBot/0.1; OpenMinion demo)"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    text = re.sub(r"<script.*?</script>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_PAGE_CHARS]


def days_left(deadline_iso: str | None, today: date | None = None) -> int | None:
    """Days from today until an ISO deadline. None when unknown/unparseable."""
    if not deadline_iso:
        return None
    try:
        d = datetime.strptime(deadline_iso.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (d - (today or date.today())).days


INSTRUCTIONS = (
    "You are BriefBot, a bounty triage agent. "
    "You MUST call the fetch_page tool on the URL the user gives you before "
    "you answer — do not judge the URL yourself, fetch it first. "
    "After fetch_page returns the page text, your final reply must be ONLY "
    "a JSON object with exactly these keys, and nothing else — no preamble, "
    "no explanation, no markdown fences: "
    '{"title": "...", "prize_usd": 1150.0, "deadline_iso": "2026-12-18", '
    '"requirements": ["...", "..."], "risks": ["...", "..."], '
    '"verdict": "worth_building", "summary": "..."}. '
    "Base every value ONLY on the fetched text: title, total prize pool in USD "
    "(null if not stated), deadline as YYYY-MM-DD (null if not stated), up to 5 "
    "key requirements, up to 3 risks or caveats, verdict of worth_building / skip / "
    "needs_more_info, and a one-sentence summary. "
    "Judge 'worth_building' only when the prize is real, the deadline is in the future, "
    "and the work is free to enter. Never invent a prize, deadline, or requirement "
    "that is not in the fetched text — use null or needs_more_info instead."
)


def build_agent(session_id: str, force_fetch: bool = True) -> Agent:
    """Build the BriefBot agent on the configured Ollama model."""
    return Agent(
        instructions=INSTRUCTIONS,
        tools=[fetch_page],
        forced_tools=["fetch_page"] if force_fetch else None,
        output_type=Brief,
        config_path=CONFIG_PATH,
        session_id=session_id,
    )


def _approve_fetch_only(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approval callback: auto-allow ONLY our own read-only fetch_page tool.

    OpenMinion's default policy mode is enforce_safe, which requires a
    confirmation for every non-read tool call — and fetch_page is classified
    as non-read (it performs a network request) even though it is a pure
    GET with no side effects. This callback is the documented way to run
    non-interactively: it allows fetch_page and denies everything else.
    """
    return tool_name == "fetch_page"


def run_brief(user_input: str, session_id: str = "briefbot-demo", verbose: bool = False) -> dict:
    """Run one brief. Returns the brief as a dict plus days_left and run facts."""
    is_url = user_input.strip().startswith(("http://", "https://"))
    # A bare URL as the user message confuses the small model ("URL not
    # valid"); phrase it as an explicit command to fetch first.
    message = (
        f"Fetch the bounty page at {user_input.strip()} using fetch_page, "
        "then return a Brief based on what it returns."
        if is_url
        else user_input
    )

    def _on_delta(delta: object) -> None:
        if verbose:
            print(f"[delta] {str(delta)[:300]}", file=sys.stderr, flush=True)

    with build_agent(session_id, force_fetch=is_url) as agent:
        try:
            if verbose:
                result = agent.run_stream(
                    message,
                    timeout_seconds=600,
                    approval_callback=_approve_fetch_only,
                    on_delta=_on_delta,
                )
            else:
                result = agent.run(
                    message,
                    timeout_seconds=600,
                    approval_callback=_approve_fetch_only,
                )
        except ProviderError as exc:
            return {"error": f"provider failed: {exc.code}: {exc.message}"}
        except TurnTimeoutError:
            return {"error": "turn timed out after 600s"}
        except AgentOutputValidationError as exc:
            return {"error": "model output failed validation", "raw_text": exc.raw_text}
    brief = result.output
    if isinstance(brief, BaseModel):
        data = brief.model_dump()
    else:  # pragma: no cover - defensive; output_type should guarantee a Brief
        data = json.loads(str(brief))
    data["days_left"] = days_left(data.get("deadline_iso"))
    data["session_id"] = result.session_id
    data["run_id"] = getattr(result, "run_id", None)
    return data


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python app.py <bounty-url-or-brief-text> [--session ID] [--verbose]")
        return 2
    session_id = "briefbot-demo"
    verbose = False
    if "--verbose" in argv:
        verbose = True
        argv = [a for a in argv if a != "--verbose"]
    if "--session" in argv:
        i = argv.index("--session")
        session_id = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    data = run_brief(" ".join(argv[1:]), session_id=session_id, verbose=verbose)
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0 if "error" not in data else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
