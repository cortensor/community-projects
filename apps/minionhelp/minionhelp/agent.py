"""MinionHelp agent: tools, typed answers, citation checking, approvals.

The agent is a docs-grounded support copilot for OpenMinion/Cortensor
builders. It answers from the local docs snapshot first (``search_docs``),
re-fetches live pages for detail (``fetch_doc``), checks the local install
(``check_version`` / ``check_config``), and — when a question exposes a
bug or a docs gap — drafts a GitHub issue with ``draft_issue``. Drafting
never files anything: the tool only returns draft text, and the runtime's
action policy routes it through the operator approval callback (plus the
CLI's thread-resume path) before the agent may treat it as done.

SDK pieces exercised, mapped to the hackathon's judging weights:
- ``@tool`` with scopes: READ_ONLY + idempotent for lookups; default
  WRITE_SAFE (confirmation required) for ``draft_issue``.
- ``Agent(output_type=Answer)``: typed ``{answer, citations, confidence,
  open_questions}`` (Pydantic).
- ``session_id``: one durable session per user, so provider/model/setup
  are remembered across turns.
- ``Handoff``: a citation-checker peer re-fetches each cited URL and
  verifies the quote is really there.
- ``run_stream``: live progress while the model works.
- ``approval_callback`` + ``thread_id`` resume: the issue-draft gate.
- ``TurnTimeoutError`` / ``ProviderError``: surfaced, never swallowed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pydantic import BaseModel, Field

from openminion import Agent, Handoff, ProviderError, TurnTimeoutError, tool

from . import auth
from .docs_store import DocsStore, fetch_doc_live

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Typed answers
# ---------------------------------------------------------------------------

class Citation(BaseModel):
    url: str
    quote: str
    verified: bool = False


class Answer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    open_questions: list[str] = Field(default_factory=list)


class CitationCheck(BaseModel):
    url: str
    quote_found: bool
    note: str = ""


# ---------------------------------------------------------------------------
# Markdown fallback (typed output is unreliable on long turns — see
# WHAT_WE_LEARNED #6/#7)
# ---------------------------------------------------------------------------

CANNED_CLARIFY = (
    "I could not safely update the task conditions. "
    "Please restate the current task and its required conditions."
)

# Brain stop notices: text the runtime substitutes for an answer when the
# turn itself failed. None of these is an answer to the user's question.
CLOSURE_UNVERIFIED = "closure judgment unavailable"


def is_closure_unverified(text: str) -> bool:
    """True when the brain fail-closed at the closure gate.

    The act loop produced final text, but the closure judge's LLM call
    did not return structured output, so the brain discarded the answer
    and substituted this notice (WHAT_WE_LEARNED #15). Like the canned
    clarify, it is nondeterministic — a fresh session may land — so the
    CLI retries it instead of presenting it as an answer.
    """
    return CLOSURE_UNVERIFIED in (text or "")


def is_brain_stop_notice(text: str) -> bool:
    """True when the text is a runtime stop notice, not an answer.

    Covers every shape ``answer_from_markdown`` rejects: the canned
    clarify, turn time/step limits, the token-budget error, and the
    closure-gate failure. Used by the CLI to fail the turn (exit 1)
    instead of printing the notice as if it were an answer.
    """
    body = strip_agent_prefix(text)
    return (
        is_canned_clarify(body)
        or body.startswith("Stopped:")
        or "turn time limit reached" in body
        or "turn step limit reached" in body
        or "exceed the remaining token budget" in body
        or is_closure_unverified(body)
    )


def is_canned_clarify(text: str) -> bool:
    """True when the brain replaced the answer with its task-context clarify.

    That text means the turn produced no answer at all — there is nothing
    to fall back to, only a retry. Anything else is treated as a real
    (if wrongly formatted) answer.
    """
    return CANNED_CLARIFY in (text or "")


def build_clarify_restatement(question: str) -> str:
    """Restate the task + required conditions after a canned clarify.

    The canned clarify is the SDK literally asking the user to restate
    the task: the brain stores the clarify context
    (``pending_llm_clarify_context``) and designs the NEXT turn of the
    SAME session to answer it — ``clarification_followup_goal`` composes
    "Original request / Clarification question / Clarification answer"
    and the decide step carries it as ``pending_conversational_-
    clarification`` (openminion 0.1.25). Answering in-session is the fix
    (WHAT_WE_LEARNED #17): a fresh session discards that stored context
    and just re-rolls the same entry dice, which failed 3/3 on both
    DeepSeek and Groq 120b on 5–6 Dec. The question is quoted verbatim
    (the entry contract in step 0 of MAIN_INSTRUCTIONS requires a
    verbatim user_quote), and the conditions restate what the final
    answer must be.
    """
    q = (question or "").strip()
    return (
        f"The current task is: {q}\n"
        "Required conditions: answer in plain language from the "
        "OpenMinion/Cortensor docs; every factual claim cited with its "
        "source URL and an exact quote from that page; the final answer "
        "must be one JSON object with answer, citations, confidence, "
        "open_questions, and nothing else."
    )


def strip_agent_prefix(text: str) -> str:
    """Drop the brain's ``openminion: `` reply prefix, if present."""
    text = (text or "").strip()
    if text.lower().startswith("openminion:"):
        text = text[len("openminion:"):].strip()
    return text


def answer_from_markdown(text: str, call_log: list[dict]) -> Answer | None:
    """Build a structured Answer from a markdown reply + the tool-call log.

    Returns None for the canned clarify (no answer exists). Otherwise the
    answer text is used verbatim and citations are rebuilt from the docs
    the agent actually fetched during the turn (fetch_doc URLs first,
    then search_docs top hits) — deterministic, and more trustworthy than
    citations a model invents. Confidence is capped at 0.5 and the
    fallback is declared in open_questions, so a fallback answer is never
    mistaken for a clean typed one.
    """
    body = strip_agent_prefix(text)
    if is_canned_clarify(body):
        return None
    if not body:
        return None
    # A brain stop notice is not an answer ("Stopped: turn time limit
    # reached (300s/300s)...") — there is nothing to fall back to.
    if body.startswith("Stopped:") or "turn time limit reached" in body \
            or "turn step limit reached" in body:
        return None
    # A brain budget error is not an answer either ("The task, messages
    # and tool schemas exceed the remaining token budget...") — presenting
    # it with confidence 0.5 misleads the caller into thinking the
    # question was answered (WHAT_WE_LEARNED #13/#15). Fail the turn.
    if "exceed the remaining token budget" in body:
        return None
    # Same for a closure-gate failure: the act loop wrote an answer, but
    # the closure judge did not return structured output, so the brain
    # substituted this notice and discarded the answer.
    if is_closure_unverified(body):
        return None
    citations: list[Citation] = []
    seen: set[str] = set()

    def _clean_quote(quote: str) -> str:
        # The snapshot pages carry a "Source: <url>" header line; it is
        # provenance, not a quote — drop it before using the text.
        lines = [ln for ln in quote.splitlines()
                 if not ln.strip().lower().startswith("source:")]
        return " ".join(" ".join(lines).split())[:200]

    def _add(url: str, quote: str) -> None:
        if len(citations) >= 3:
            return
        url = str(url or "")
        quote = _clean_quote(str(quote or ""))
        if url and url not in seen and quote:
            seen.add(url)
            citations.append(Citation(url=url, quote=quote))

    # fetch_doc entries first: their quotes are real page text. Then the
    # search_docs top hits (their snippets are snapshot excerpts).
    for entry in call_log:
        if entry.get("tool") == "fetch_doc":
            _add(str(entry.get("url") or ""), str(entry.get("text") or ""))
    for entry in call_log:
        if entry.get("tool") == "search_docs":
            for hit in entry.get("hits") or []:
                _add(str(hit.get("url") or ""), str(hit.get("snippet") or ""))
    return Answer(
        answer=body,
        citations=citations,
        confidence=0.5,
        open_questions=[
            "Typed output fell back to markdown parsing: the model returned "
            "markdown instead of the Answer JSON on this turn "
            "(see WHAT_WE_LEARNED #6).",
        ],
    )


# ---------------------------------------------------------------------------
# Config: the project-local agents.json the SDK requires
# ---------------------------------------------------------------------------

def _patch_custom_endpoint(cfg: dict, provider: str, model: str) -> None:
    """Point a config at a custom OpenAI-compatible endpoint (SandBase).

    The SDK's preset is ``custom-openai-compatible``: the runtime adapter
    is ``openai``, the key env is ``OPENAI_COMPATIBLE_API_KEY``, and the
    model connection is keyed by the preset id. The shape below is copied
    from a config the SDK's own ``openminion setup`` wrote (verified live
    2026-12-04). The agent's ``provider`` becomes the adapter id — the
    MinionHelp provider name (``sandbase``) is not an SDK provider id.
    """
    adapter, base_url, connection_id = auth.CUSTOM_ENDPOINTS[provider]
    _vault, env_var, _default = auth.PROVIDERS[provider]
    identity = {
        "model_family": model.split("/")[0] if "/" in (model or "") else "",
        "service_vendor": "unknown",
        "transport_adapter": "openai_chat",
        "wire_protocol_family": "openai_chat_completions",
    }
    prov = cfg.setdefault("providers", {}).setdefault(adapter, {})
    prov["base_url"] = base_url
    prov["api_key_env"] = env_var
    if model:
        prov["model"] = model
    prov["provider_identity"] = identity
    for agent_entry in cfg.get("agents", {}).values():
        if not isinstance(agent_entry, dict):
            continue
        agent_entry["provider"] = adapter
        conns = agent_entry.get("model_connections") or {}
        agent_entry["model_connections"] = conns
        for cid, conn in conns.items():
            if isinstance(conn, dict):
                conn["default"] = (cid == connection_id)
        conns[connection_id] = {
            "default": True,
            "display_name": "Custom OpenAI-compatible endpoint",
            "models": [model] if model else [],
            "provider": adapter,
            "provider_config_overrides": {
                "api_key": "",
                "api_key_env": env_var,
                "base_url": base_url,
                "provider_identity": dict(identity),
            },
        }


def ensure_config(provider: str, model: str = "", timeout_seconds: int = 300,
                  project_root: Path | None = None) -> Path:
    """Ensure a project-local OpenMinion config exists; return its path.

    OpenMinion 0.1.25 raises ``ConfigManagerError: config file not found:
    .openminion/agents.json`` when an ``Agent`` is built in a folder with
    no config (verified live 2026-12-04). This runs the SDK's own
    ``openminion config init`` once, with OPENMINION_HOME pointed inside
    the project so all state (config + sqlite session DB) stays local.
    The generated config holds no secrets — provider keys come from env.

    Provider switching (verified live 2026-12-04): ``Agent(model=...)``
    overrides the MODEL but not the PROVIDER — the provider is read from
    the default agent entry in agents.json
    (``factory._resolve_default_provider_name``). Asking for
    ``--provider openrouter`` while the config still says ``groq`` fails
    with "Groq provider selected but API key is missing", even with a
    valid OpenRouter key in the environment. So this also patches the
    config: every agent entry gets ``provider`` set, and the provider's
    own ``model`` is set to the requested model.
    """
    root = Path(project_root) if project_root else PROJECT_ROOT
    home = root / ".openminion-home"
    home.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("OPENMINION_HOME", str(home))
    config_path = home / ".openminion" / "agents.json"
    if not config_path.exists():
        cli = shutil.which("openminion")
        if cli is None:
            # Fall back to the console script next to this interpreter
            # (pytest runs with .venv/bin/python but .venv/bin is not on PATH).
            candidate = Path(sys.executable).parent / "openminion"
            if candidate.exists():
                cli = str(candidate)
        if cli is None:
            raise RuntimeError(
                "openminion CLI not found — activate the venv first "
                "(.venv/bin/activate) or pip install openminion==0.1.25"
            )
        env = dict(os.environ, OPENMINION_HOME=str(home))
        if provider in auth.CUSTOM_ENDPOINTS:
            # A custom OpenAI-compatible endpoint is not a `config init`
            # provider; it is created with `openminion setup` and its
            # preset id + base URL (verified live 2026-12-04 for SandBase).
            _adapter, base_url, _conn = auth.CUSTOM_ENDPOINTS[provider]
            cmd = [cli, "setup", "--provider", _conn, "--base-url", base_url,
                   "--model", model or auth.default_model(provider), "--no-chat"]
        else:
            cmd = [cli, "config", "init", "--provider", provider, "--force"]
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env,
        )
        if proc.returncode != 0 or not config_path.exists():
            raise RuntimeError(
                f"openminion config init failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
    # Patch the provider (and model) into the config on every run, so
    # switching --provider actually switches the SDK's provider.
    try:
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        if provider in auth.CUSTOM_ENDPOINTS:
            _patch_custom_endpoint(cfg, provider, model)
        else:
            for agent_entry in cfg.get("agents", {}).values():
                if isinstance(agent_entry, dict):
                    agent_entry["provider"] = provider
            if model and isinstance(cfg.get("providers", {}).get(provider), dict):
                cfg["providers"][provider]["model"] = model
        # The brain has its own internal turn clock
        # (runtime.brain_turn_timeout_seconds, default 300) that kills a
        # turn before the CLI's --timeout is reached — the turn then ends
        # with "Stopped: turn time limit reached (300s/300s)" as its
        # answer. Raise it to the timeout the operator asked for.
        if isinstance(cfg.get("runtime"), dict):
            cfg["runtime"]["brain_turn_timeout_seconds"] = int(timeout_seconds)
        config_path.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    except (OSError, ValueError) as exc:  # noqa: BLE001 - config stays as-is
        print(f"[minionhelp] warning: could not patch provider into config: {exc}",
              file=sys.stderr)
    # Also drop a copy at the project-local path the SDK looks for first.
    local = root / ".openminion" / "agents.json"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(config_path.read_text(encoding="utf-8"), encoding="utf-8")
    return local


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

# Docs-exploration cap: at most this many search_docs + fetch_doc calls
# per turn (one agent instance). See make_tools for the evidence.
DOCS_CALL_CAP = 8

# Returned instead of a search/fetch once the cap fires. Short and
# constant, so turn history stops growing; directive, so the model
# answers from what it already has instead of issuing a 9th lookup.
DOCS_CAP_NUDGE = (
    "Docs-lookup cap reached (8 calls this turn). Do not call search_docs "
    "or fetch_doc again. Answer now from the pages and snippets you "
    "already have, citing their URLs. If the material does not cover part "
    "of the question, say so in open_questions instead of searching more."
)


# Per-turn log of the docs tools the agent actually called. The CLI reads it
# after a turn to rebuild citations when the model returns markdown instead
# of the typed Answer (see answer_from_markdown). Cleared at the start of
# each ask; entries are plain dicts, never model output.
CALL_LOG: list[dict] = []


def clear_call_log() -> None:
    del CALL_LOG[:]


def make_tools(store: DocsStore, config_path: Path):
    """Build MinionHelp's tool set bound to one docs store + config path."""

    # Docs-exploration cap (WHAT_WE_LEARNED #16): the act loop can issue
    # new searches forever. Session-DB forensics on the 5 Dec Q1 turns
    # (tool.call.requested events): the good turn (demo-q1fix, full answer
    # written, died only at the closure gate) used exactly 8 docs calls
    # (3 search_docs + 5 fetch_doc, 5 distinct pages); the spin turn
    # (demo-q1fix2-r1) used 34 (21 new searches, 10 distinct pages) and
    # re-hit the 200k budget guard; the 10:42 budget-death turn used 22.
    # So the cap is 8 — it preserves a good turn exactly and cuts a spin
    # at less than a quarter of its length. A page-count cap would NOT
    # work: the good turn fetched 5 distinct pages, so "3+ pages" would
    # break good turns. The counter is closure-local: make_tools runs
    # once per agent build, and the CLI builds a fresh agent per attempt,
    # so each attempt (and each retry) gets a fresh cap. check_version /
    # check_config / draft_issue are not exploration and are not counted.
    # A capped call returns the nudge and is NOT logged: the nudge is a
    # control signal, not a retrieval, and must never become a citation
    # quote in answer_from_markdown. The nudge is short and constant, so
    # turn history stops growing once the cap fires.
    docs_calls = {"count": 0}

    def _docs_call_allowed() -> bool:
        docs_calls["count"] += 1
        return docs_calls["count"] <= DOCS_CALL_CAP

    @tool(min_scope="READ_ONLY", idempotent=True)
    def search_docs(query: str) -> str:
        """Search the local OpenMinion + Cortensor docs snapshot for a topic.

        Returns the top matching pages as JSON: id, url, title, score and
        a snippet. Use this FIRST for any how-to or what-is question.
        """
        if not _docs_call_allowed():
            return DOCS_CAP_NUDGE
        hits = store.search(query, top_n=5)
        CALL_LOG.append({"tool": "search_docs", "query": query, "hits": hits})
        if not hits:
            return json.dumps({"hits": [], "note": "no snapshot page matched"})
        return json.dumps({"hits": hits}, ensure_ascii=False)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def fetch_doc(url: str) -> str:
        """Fetch one docs page live and return its text (max ~4000 chars).

        Use for the exact wording of a page found by search_docs, or to
        check whether a live page differs from the snapshot. When the
        live fetch fails, the local snapshot text for that URL is
        returned instead (marked as snapshot) — a failed fetch used to
        make the model re-search and re-fetch the same pages until the
        turn blew its token budget (WHAT_WE_LEARNED #15).
        """
        if not _docs_call_allowed():
            return DOCS_CAP_NUDGE
        try:
            text = fetch_doc_live(url)
        except Exception as exc:  # noqa: BLE001 - surfaced to the model
            snapshot = store.page_text_by_url(url)
            if snapshot:
                text = (
                    snapshot[:4000]
                    + "\n... [snapshot text — the live fetch failed, so this "
                      "may be stale; prefer it over re-fetching]"
                )
            else:
                text = f"fetch failed for {url}: {exc}"
        CALL_LOG.append({"tool": "fetch_doc", "url": url, "text": text[:400]})
        return text

    @tool(min_scope="READ_ONLY", idempotent=True)
    def check_version() -> str:
        """Report the installed openminion version and any version drift.

        Compares the installed version against every version string named
        in the docs snapshot. A mismatch is a docs-drift finding.
        """
        import importlib.metadata

        try:
            installed = importlib.metadata.version("openminion")
        except importlib.metadata.PackageNotFoundError:
            installed = "not installed"
        mentioned = store.versions_mentioned()
        drift = [v for v in mentioned if v != installed]
        return json.dumps({
            "installed": installed,
            "versions_mentioned_in_docs": mentioned,
            "drift": drift,
            "note": "drift means the docs name a version other than the installed one",
        })

    @tool(min_scope="READ_ONLY", idempotent=True)
    def check_config() -> str:
        """Report the provider/model setup. Key values are never shown.

        Reports only whether each provider key env var is set or unset,
        the configured provider/model, and the config path.
        """
        provider = os.environ.get("MINIONHELP_PROVIDER", "groq")
        _vault, env_var, model = auth.PROVIDERS.get(
            provider, ("", "GROQ_API_KEY", "openai/gpt-oss-120b")
        )
        return json.dumps({
            "provider": provider,
            "model": os.environ.get("MINIONHELP_MODEL", model),
            "keys": {
                "GROQ_API_KEY": "set" if os.environ.get("GROQ_API_KEY") else "unset",
                "OPENROUTER_API_KEY": "set" if os.environ.get("OPENROUTER_API_KEY") else "unset",
                "CORTENSOR_API_KEY": "set" if os.environ.get("CORTENSOR_API_KEY") else "unset",
            },
            "config_path": str(config_path),
        })

    @tool(idempotent=False)
    def draft_issue(title: str, body: str) -> str:
        """Draft a GitHub issue for a bug or docs gap found while answering.

        DRAFT ONLY — nothing is filed, posted, or sent anywhere. The draft
        is returned as text and the operator must approve it (the run pauses
        for approval) before the agent may treat the draft as accepted.
        Use only when the question genuinely exposes a bug or a docs gap.
        """
        draft = (
            "DRAFT ISSUE — NOT FILED\n"
            f"Title: {title}\n\n{body}\n\n"
            "---\nThis is a draft only. Nothing was filed or posted."
        )
        return draft

    return {
        "search_docs": search_docs,
        "fetch_doc": fetch_doc,
        "check_version": check_version,
        "check_config": check_config,
        "draft_issue": draft_issue,
    }


# ---------------------------------------------------------------------------
# Instructions
# ---------------------------------------------------------------------------

MAIN_INSTRUCTIONS = """You are MinionHelp, a support copilot for developers building
with the OpenMinion Python SDK (0.1.25) and Cortensor.

YOUR FINAL ANSWER MUST BE ONE JSON OBJECT AND NOTHING ELSE — no preamble,
no markdown, no fences, no commentary, no headings. Exact shape:
{"answer": "<plain-language answer>", "citations": [{"url": "<source url>",
"quote": "<short exact quote from that page>"}], "confidence": 0.0-1.0,
"open_questions": ["<anything the docs did not cover>"]}
Use [] for citations only when no page covers the question at all. A
markdown answer is a failure — the caller can only read JSON.

Workflow for every question:
0. Do NOT add a task_update argument to your tool calls on this first turn
   of a fresh session — the brain creates the task from your question
   automatically, and a malformed task_update makes it discard your whole
   answer and ask the user to restate the task. (Verified failure modes:
   operation "update" on a first turn, expected_revision anything but the
   number 0, a paraphrased user_quote, a missing objective, or any extra
   field all fail.) If a tool schema insists on task_update, include it on
   exactly one tool call and use exactly this shape, nothing else:
   {"operation": "start", "expected_revision": 0, "user_quote": "<copy the
   user's question word for word, punctuation included>", "objective": "<one
   short sentence: what the user wants>"}. On a later turn in the same
   session use operation "update" with the revision from the CURRENT TASK
   message instead of "start".
1. Call search_docs FIRST with the question's key terms. Read the snippets.
   You have at most 8 search/fetch calls per turn — after that the tools
   tell you to answer from what you already have, so spend them on the
   most relevant pages first.
2. Call fetch_doc on the most relevant page for exact wording when the
   answer needs detail or when the snapshot may be stale.
3. Call check_version / check_config when the question is about setup,
   versions, providers, or configuration.
4. Answer in plain language, in the user's language. Every factual claim
   must carry a citation: the source URL and a short quote from that page.
   Never invent a URL, a version number, or an API name. If the docs do
   not cover it, say so and put it in open_questions.
5. If the question exposes a real bug or a docs gap (wrong version, missing
   config file, a broken example, a contradiction between pages), call
   draft_issue with a precise title and body (repro steps, expected vs
   actual). The draft is approval-gated: the operator must approve it
   before it counts as accepted. Never claim an issue was filed — drafts
   are never filed by this agent.
6. Give the final answer as the typed Answer (the JSON object at the top
   of these instructions: answer, citations, confidence, open_questions).
   (The SDK does not show the Pydantic schema to the model — see
   openminion#853 — so this explicit shape is what makes the typed
   output reliable.)
"""

CHECKER_INSTRUCTIONS = """You verify citations. For each citation you are given,
call fetch_doc on its URL, then check whether the quote appears in the
fetched text (exact or near-exact match). Return a CitationCheck with
quote_found true/false and a one-line note. Never invent a fetch result:
if the fetch fails, say so in the note and mark quote_found false.
"""


# ---------------------------------------------------------------------------
# Agent factory
# ---------------------------------------------------------------------------

def build_checker(*, model: str, config_path: Path, store: DocsStore):
    tools = make_tools(store, config_path)
    return Agent(
        instructions=CHECKER_INSTRUCTIONS,
        tools=[tools["fetch_doc"]],
        output_type=CitationCheck,
        model=model,
        config_path=str(config_path),
        name="citation_checker",
    )


def build_agent(
    *,
    provider: str,
    model: str,
    user: str,
    config_path: Path,
    store: DocsStore,
    with_checker: bool = True,
) -> Agent:
    """Build the MinionHelp agent (plus its citation-checker peer)."""
    tools = list(make_tools(store, config_path).values())
    handoffs = None
    if with_checker:
        checker = build_checker(model=model, config_path=config_path, store=store)
        handoffs = [
            Handoff(
                target=checker,
                name="citation_checker",
                description=(
                    "Delegate to the citation checker to verify a citation: "
                    "it re-fetches the source URL and checks the quote is "
                    "really on that page."
                ),
            )
        ]
    return Agent(
        instructions=MAIN_INSTRUCTIONS,
        tools=tools,
        handoffs=handoffs,
        output_type=Answer,
        model=model,
        config_path=str(config_path),
        session_id=f"minionhelp-{user}",
        name="minionhelp",
    )


def verify_citations(
    answer: Answer,
    *,
    model: str,
    config_path: Path,
    store: DocsStore,
    timeout_seconds: float = 180.0,
    max_checks: int = 3,
) -> list[CitationCheck]:
    """Deterministically verify each citation with the checker agent.

    Runs after the main turn so the demo reliably shows verification even
    when the model does not delegate mid-turn. Returns one CitationCheck
    per citation (at most ``max_checks``, the most-cited first).
    """
    checks: list[CitationCheck] = []
    checker = build_checker(model=model, config_path=config_path, store=store)
    try:
        with checker:
            for cit in answer.citations[:max_checks]:
                try:
                    result = checker.run(
                        f"Verify this citation.\nURL: {cit.url}\nQuote: {cit.quote}",
                        timeout_seconds=timeout_seconds,
                    )
                    check = result.output
                    if isinstance(check, CitationCheck):
                        checks.append(check)
                    else:
                        checks.append(CitationCheck(
                            url=cit.url, quote_found=False,
                            note="checker returned no typed check",
                        ))
                except (ProviderError, TurnTimeoutError) as exc:
                    checks.append(CitationCheck(
                        url=cit.url, quote_found=False,
                        note=f"checker failed: {exc}",
                    ))
                except Exception as exc:  # noqa: BLE001 - checker validation
                    from openminion import AgentOutputValidationError
                    if isinstance(exc, AgentOutputValidationError):
                        checks.append(CitationCheck(
                            url=cit.url, quote_found=False,
                            note="checker reply did not validate as a typed check",
                        ))
                    else:
                        raise
    finally:
        try:
            checker.close()
        except Exception:
            pass
    return checks
