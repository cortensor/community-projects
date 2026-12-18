"""OpenMinion agent core: tools, memory, verifier subagent, fallback chain, and morning reports."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

import httpx
from openminion import APIRuntime, Agent, tool

from night_shift.collectors import CollectorResult, run_all_collectors
from night_shift.config import NightShiftConfig
from night_shift.grounding import GroundingResult, mask_iso_dates, numbers_in, verify_report_grounding
from night_shift.openminion_ops import capture_and_store_session_timeline
from night_shift.storage import (
    compute_metric_baseline,
    get_last_report,
    get_latest_metrics,
    get_metrics_as_of,
    get_previous_report,
    init_db,
    list_incidents,
    save_report,
    utc_now_iso,
)
from night_shift.telegram import TelegramDeliveryResult, send_telegram_message
from night_shift.observability import capture_handled, capture_problem


MORNING_INSTRUCTIONS = (
    "You are Night Shift, a concise Cortensor network operations reporter formatted for mobile Telegram screens. "
    "Output plain text lines only (no JSON, no code blocks, no markdown fences). "
    "Use exactly this layout:\n"
    "Cortensor Night Shift — YYYY-MM-DD\n"
    "- Chain: <explorer.total_blocks> blocks, <explorer.transactions_today> tx today.\n"
    "- Block time: <explorer.average_block_time_ms divided by 1000>s avg.\n"
    "- Nodes: <dashboard.active_nodes_5m> active / <dashboard.total_nodes_registered> registered.\n"
    "- Portal: <copy the Portal line given in the prompt, word for word>\n"
    "(optionally one or two more '- ' lines for other notable metrics)\n"
    "What changed since yesterday: <one sentence>\n"
    "Incidents: <one sentence>\n"
    "Takeaway: <optional one concise analytical sentence comparing today with the rolling baseline, yesterday, or Portal health — using ONLY numbers provided>\n"
    # The placeholders name the stored keys: with "<blocks>" the model wrote
    # explorer.latest_block_height on the Chain line on 4 and 7 Dec (both numbers are stored).
    "The <...> placeholders name the exact metric keys to use; explorer.latest_block_height is not the block count. "
    "Every number you write must appear verbatim in the metrics, yesterday deltas, or computed baselines provided. "
    "Do not use scientific notation; skip network_utilization_pct if near zero. Do not invent figures or forecasts."
)


INCIDENT_LOOKBACK_HOURS = 24


def _unwrap_agent_text(raw: str) -> str:
    """Strip OpenMinion agent prefixes and unwrap accidental JSON answer envelopes."""
    txt = raw.strip()
    for prefix in ("night-shift:", "verifier:"):
        if txt.lower().startswith(prefix):
            txt = txt[len(prefix) :].strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if len(lines) >= 2:
            txt = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
    # Some models answer with OpenMinion's action syntax as plain text ("task_update {...}" then
    # respond(answer="...")): the report is the answer string (9 Dec 2026 morning report). The same
    # call also came as respond { answer: "..." freshness: local_only } (12 Dec 2026 morning report)
    # and with no bracket, respond and answer="..." on separate lines (16 Dec 2026 morning report).
    leaked = re.search(
        r'\brespond\s*[({]?\s*"?answer"?\s*[:=]\s*"((?:[^"\\]|\\.)*)"', txt, re.S
    )
    if leaked:
        try:
            return json.loads('"' + leaked.group(1) + '"', strict=False).strip()
        except ValueError as exc:
            capture_handled(exc, "agent.py:unwrap_respond")
    if txt.startswith("{") and '"answer"' in txt:
        try:
            obj = json.loads(txt)
            ans = obj.get("response", {}).get("answer") if isinstance(obj, dict) else None
            if isinstance(ans, str) and ans.strip():
                return ans.strip()
        except ValueError as exc:
            capture_handled(exc, "agent.py:59")
            pass
    return txt


REPORT_TITLE = "Cortensor Night Shift"


def _report_from_reporter_text(raw: str) -> str:
    """The reporter's text, starting at the report's title line. On a VM rerun with the 12 Dec 2026
    data the repair turn wrote OpenMinion's task_update call as a line of text and then the whole
    report under it; the layout check failed on the first line. Only the reporter's text goes
    through this: the verifier's reply keeps its own first line."""
    txt = _unwrap_agent_text(raw)
    lines = txt.splitlines()
    for i, line in enumerate(lines):
        if i > 0 and line.strip().startswith(REPORT_TITLE):
            return "\n".join(lines[i:]).strip()
    return txt


# OpenMinion's canned reply when its task-entry step rejects the model's task update
# (modules/brain/loop/context/task_entry.py, reason_code invalid_task_context_update).
OPENMINION_CLARIFY_MARK = "could not safely update the task conditions"

# OpenMinion's freshness guard (modules/brain/runtime/verification/policy.py,
# build_freshness_failure_message). Its LLM classifier sometimes marks the morning prompt as
# needing exact-date evidence from a tool; the reporter has no tools, so the guard replaces the
# whole draft with this sentence. Same prompt shape: needs_exact_date false on 3, 4, 5 and 7 Dec,
# true on 6 and 8 Dec. The classifier is not deterministic, so one fresh-session retry is worth it.
OPENMINION_FRESHNESS_MARKS = (
    "couldn't provide a grounded current",
    "could not produce a grounded current answer",
)


LATEST_BLOCK_PREFIX = "explorer.latest_block_"


def prompt_metrics(flat_metrics: dict[str, float]) -> dict[str, float]:
    """Metrics the reporter sees. Values JSON would print in scientific notation (such as
    explorer.network_utilization_pct, 4.3e-08) and timing internals are left out: the model
    rewrote 4.2754e-08 as "0.00004275%" on 9 Dec 2026, a number the grounding scan cannot match.
    The latest block's own figures are left out too: the model wrote explorer.latest_block_height
    on the Chain line instead of explorer.total_blocks on 4, 7 and 12 Dec 2026, although the layout
    names the key. The grounding scan, the line check and the verifier still see every metric."""
    return {
        k: v
        for k, v in flat_metrics.items()
        if not k.endswith("_query_time_s")
        and not (v != 0 and abs(v) < 1e-4)
        and not k.startswith(LATEST_BLOCK_PREFIX)
    }


def report_prompt_opening(report_date: str, tz_name: str) -> str:
    """First line of the morning prompt. It tells OpenMinion's freshness classifier the truth:
    the answer is a summary of a stored, dated snapshot that is all in the prompt.

    Measured on the VM on 8 Dec with that day's real prompt, the classifier's own instructions and
    model (google/gemini-2.5-flash-lite, 10 calls each): the old opening "Morning report date:
    <date> (09:00 UTC). Latest stored Cortensor metrics:" was classified needs_exact_date 10/10;
    this opening 0/10. The data after it is unchanged.
    """
    return (
        f"Summarise this stored snapshot (collected by Night Shift, dated {report_date} 09:00 {tz_name}; "
        "everything needed is below, no lookup).\n"
    )


def is_openminion_freshness_refusal(text: str) -> bool:
    """True when the reporter's text is OpenMinion's freshness-guard reply, not a report."""
    low = (text or "").strip().lower()
    return any(mark in low for mark in OPENMINION_FRESHNESS_MARKS)

VERIFIER_INSTRUCTIONS = (
    "You are the Night Shift numeric auditor subagent. Compare the candidate morning report against the "
    "exact stored metrics, yesterday deltas, baselines, and incident records. "
    "Reply with EXACTLY ONE of:\n"
    "APPROVED: <brief reason>\n"
    "CORRECTED: <rewritten phone-friendly report using ONLY verified numbers from the stored metrics>\n"
    "BLOCKED: <specific ungrounded or misleading claim found>"
)


@dataclass(frozen=True)
class AgentTurnTelemetry:
    provider: str
    model: str
    latency_ms: float
    tokens: int
    prompt_tokens: int
    completion_tokens: int
    llm_calls_count: int
    cost_usd: float | None
    ok: bool
    error: str | None = None


@dataclass(frozen=True)
class VerifierOutcome:
    ran: bool
    verdict: str  # "approved" | "corrected" | "blocked" | "unparsed" | "skipped" | "error"
    reason: str
    corrected: bool
    original_body: str
    final_body: str
    run_id: str | None = None
    tokens: int = 0
    llm_calls_count: int = 0


@dataclass(frozen=True)
class PortalComparisonOutcome:
    enabled: bool
    ran: bool
    portal_ok: bool
    portal_latency_ms: float
    portal_grounding_ok: bool
    primary_latency_ms: float
    portal_error: str | None = None
    portal_tokens: int = 0


@dataclass(frozen=True)
class MorningReportOutcome:
    report_date: str
    body: str
    grounding: GroundingResult
    delivery: TelegramDeliveryResult | None
    used_model: bool
    session_id: str
    run_id: str | None
    error: str | None = None
    telemetry: AgentTurnTelemetry | None = None
    verifier: VerifierOutcome | None = None
    portal_comparison: PortalComparisonOutcome | None = None
    fallback_switches: int = 0
    fallback_chain: list[dict[str, Any]] = field(default_factory=list)
    timeline_excerpt: dict[str, Any] | None = None
    # Why the deterministic report was sent instead of the model's text (None: model text sent).
    template_used_because: str | None = None
    # OpenMinion freshness refusals seen on this report (first try, and the retry if it refused too).
    reporter_refusals: list[str] = field(default_factory=list)
    memory_hint_read: str | None = None


def extract_agent_telemetry(
    res: Any,
    *,
    latency_ms: float,
    provider: str,
    model: str,
) -> AgentTurnTelemetry:
    """Extract normalized token, call count, latency, and cost telemetry from OpenMinion AgentRunResult."""
    stats = getattr(res, "stats", None) or {}
    meta = getattr(res, "metadata", None) or {}
    if not isinstance(stats, dict):
        stats = {}
    if not isinstance(meta, dict):
        meta = {}

    prompt_tok = int(
        stats.get("prompt_tokens")
        or meta.get("usage_prompt_tokens")
        or meta.get("prompt_tokens")
        or 0
    )
    comp_tok = int(
        stats.get("completion_tokens")
        or meta.get("usage_completion_tokens")
        or meta.get("completion_tokens")
        or 0
    )
    total_tok = int(
        stats.get("total_tokens")
        or meta.get("total_tokens_used")
        or meta.get("usage_total_tokens")
        or (prompt_tok + comp_tok)
    )
    llm_calls = int(
        stats.get("llm_calls_count")
        or meta.get("llm_calls_count")
        or stats.get("calls")
        or 1
    )
    raw_cost = stats.get("cost_usd") or meta.get("cost_usd")
    cost_usd = float(raw_cost) if raw_cost is not None else None
    return AgentTurnTelemetry(
        provider=provider,
        model=model,
        latency_ms=round(latency_ms, 2),
        tokens=total_tok,
        prompt_tokens=prompt_tok,
        completion_tokens=comp_tok,
        llm_calls_count=llm_calls,
        cost_usd=cost_usd,
        ok=True,
        error=None,
    )


def build_night_shift_tools(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
) -> list[Any]:
    """Create OpenMinion @tool callables bound to the project's SQLite store."""
    target_db = db_path or config.db_path
    init_db(target_db)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def collect_cortensor_signals() -> str:
        """Collect current metrics from Cortensor Explorer, Dashboard backend, and Portal health."""
        results = run_all_collectors(config, db_path=target_db, client=http_client)
        summary = [
            {
                "source": r.source,
                "ok": r.ok,
                "latency_ms": round(r.latency_ms, 2),
                "metric_count": len(r.metrics),
                "error": r.error,
            }
            for r in results
        ]
        return json.dumps(summary, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_latest_metrics() -> str:
        """Return the latest recorded Cortensor network metrics from SQLite."""
        latest = get_latest_metrics(target_db)
        return json.dumps(latest, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_metric_baseline(metric_name: str) -> str:
        """Return rolling mean, min, max, and sample count for one Cortensor metric."""
        baseline = compute_metric_baseline(target_db, metric_name)
        return json.dumps(baseline or {"error": "no_history"}, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_last_morning_report() -> str:
        """Return the most recent morning report stored in SQLite."""
        report = get_last_report(target_db)
        if not report:
            return json.dumps({"status": "none"})
        # Only what the report says: /ask is public, and the row also holds the delivery chat id.
        public = ("report_date", "created_at", "body", "grounding_ok", "delivered")
        return json.dumps({k: report[k] for k in public}, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_portal_probe_history(days: int = 7) -> str:
        """Return recent daily Cortensor Portal probe measurements (per-model latency and grounding)."""
        from night_shift.portal_probe import load_probe_history

        return json.dumps(load_probe_history(config.runs_dir, days=max(1, min(days, 14))), ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def query_recent_incidents(limit: int = 10) -> str:
        """Return recent anomaly incidents and their approval statuses from SQLite."""
        return json.dumps(list_incidents(target_db)[: max(1, min(limit, 25))], ensure_ascii=True)

    return [
        collect_cortensor_signals,
        query_latest_metrics,
        query_metric_baseline,
        query_last_morning_report,
        query_portal_probe_history,
        query_recent_incidents,
    ]


ASK_INSTRUCTIONS = (
    "You are Night Shift, a concise Cortensor network operations assistant. "
    "The message holds finished records, one fact per line, each starting with its name in square brackets. "
    "Pick the 1 to 4 facts that answer the question, the most direct one first, "
    "and reply only with their names, exactly as written in the brackets, separated by commas. "
    "If no fact covers the question, reply only: Not recorded by Night Shift."
)
ASK_NOT_RECORDED = "Not recorded by Night Shift."

# Metric, fact name, label, and how a stored value is written, for the facts a question is answered from.
ASK_FACT_METRICS: tuple[tuple[str, str, str, Callable[[float], str]], ...] = (
    ("dashboard.active_nodes_5m", "active-nodes", "Active nodes now", lambda v: f"{v:g}"),
    ("explorer.average_block_time_ms", "block-time", "Average block time now", lambda v: f"{round(v / 1000.0, 2):g} s"),
    ("explorer.transactions_today", "transactions-today", "Transactions so far today", lambda v: f"{int(v)}"),
    ("explorer.gas_price_average", "gas-price", "Average gas price now", lambda v: f"{v:g}"),
)


def _probe_day_fact(day: dict[str, Any], *, latest: bool) -> str:
    results = day["results"]
    ok = [f"{m} ({round(float(r.get('latency_ms') or 0.0) / 1000.0, 1):g} s)" for m, r in results.items() if r.get("ok")]
    bad = [f"{m} ({r.get('error') or 'no answer'})" for m, r in results.items() if not r.get("ok")]
    title = "Last daily Portal probe" if latest else "Portal probe"
    line = f"{title}, {day['date']}: {len(ok)} of {len(results)} models answered."
    if ok:
        line += f" Answered: {', '.join(ok)}."
    if bad:
        line += f" Did not answer: {', '.join(bad)}."
    return line


def stored_facts(config: NightShiftConfig, *, db_path: Path) -> dict[str, str]:
    """What a public question may be answered from: named, complete sentences built from stored values.

    Incident notes that nobody approved are only counted; their text stays behind the approval gate.
    """
    from night_shift.portal_probe import load_probe_history

    latest = {k: float(v["value"]) for k, v in get_latest_metrics(db_path).items()}
    facts: dict[str, str] = {}
    for name, key, label, fmt in ASK_FACT_METRICS:
        if name not in latest:
            continue
        line = f"{label}: {fmt(latest[name])}"
        if name == "dashboard.active_nodes_5m" and "dashboard.total_nodes_registered" in latest:
            line += f" of {int(latest['dashboard.total_nodes_registered'])} registered"
        base = compute_metric_baseline(db_path, name)
        if base and base["count"] >= 2 and name != "explorer.transactions_today":
            mean, low, high = (fmt(round(base[k], 2)) for k in ("mean", "min", "max"))
            line += f"; over the last {int(base['count'])} readings the mean was {mean}, lowest {low}, highest {high}"
        facts[key] = line + "."
    for name, key, label in (
        ("explorer.total_blocks", "total-blocks", "Blocks in total"),
        ("explorer.total_transactions", "total-transactions", "Transactions in total"),
        ("explorer.total_addresses", "total-addresses", "Addresses in total"),
        ("dashboard.distinct_node_versions", "node-versions", "Node software versions in use"),
    ):
        if name in latest:
            facts[key] = f"{label}: {int(latest[name])}."
    if "portal.healthy" in latest:
        state = "ok" if latest["portal.healthy"] >= 1.0 else "degraded"
        sessions = int(latest.get("portal.tracked_sessions", 0))
        facts["portal-health"] = f"Portal health check: {state}, {sessions} sessions."

    days = load_probe_history(config.runs_dir, days=7)["days"]
    for i, day in enumerate(reversed(days)):
        facts["portal-probe-latest" if i == 0 else f"portal-probe-{day['date']}"] = _probe_day_fact(day, latest=i == 0)
    for model in sorted({m for day in days for m in day["results"]}):
        seen = [day["results"][model] for day in days if model in day["results"]]
        good = sum(1 for rec in seen if rec.get("ok"))
        errors = sorted({str(rec.get("error") or "no answer") for rec in seen if not rec.get("ok")})
        facts[f"model-{model}-this-week"] = (
            f"Portal model {model} answered on {good} of the last {len(seen)} probe days"
            + (f"; failures: {', '.join(errors)}." if errors else ".")
        )

    report = get_last_report(db_path)
    if report:
        changed = next((row for row in str(report["body"]).splitlines() if row.startswith("What changed")), "")
        facts["last-morning-report"] = f"Last morning report: {report['report_date']}. {changed}".strip()
    incidents = list_incidents(db_path)
    pending = sum(1 for i in incidents if i.get("status") == "pending_approval")
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    recent = sum(1 for i in incidents if str(i.get("created_at") or "") >= week_ago)
    facts["incidents"] = (
        f"Network incidents recorded in the last 7 days: {recent} ({len(incidents)} since the start); "
        f"waiting for approval: {pending}."
    )
    published = [i for i in incidents if i.get("status") == "approved_sent"][:5]
    for n, inc in enumerate(published, start=1):
        facts[f"incident-note-{n}"] = f"Published incident note: {inc.get('summary')}"
    return facts


def _fact_words(text: str) -> set[str]:
    """Words, dates, model names and numbers of a sentence, with plural endings dropped."""
    tokens = re.findall(r"\d{4}-\d{2}-\d{2}|[a-z]+-\d+b|\d+(?:\.\d+)?|[a-z]+\d*", text.lower())
    return {t[:-1] if len(t) > 3 and t.endswith("s") else t for t in tokens if len(t) > 2 or t[0].isdigit()}


def facts_in_answer(answer: str, facts: dict[str, str]) -> list[str]:
    """The stored facts behind the model's reply, in its order.

    The model either names the facts or answers in its own words; each of its sentences then stands for the one
    fact it shares the most (and the rarest) words with. Only the facts are returned, never the model's sentence,
    so a wrong word, date or number in it cannot reach the chat.
    """
    words = {name: _fact_words(f"{name} {fact}") for name, fact in facts.items()}
    models = {name: name.removeprefix("model-").removesuffix("-this-week") for name in facts if name.startswith("model-")}
    weight = {w: 1.0 / sum(w in known for known in words.values()) for known in words.values() for w in known}
    picked: list[str] = []
    for sentence in re.split(r"\n|,\s*(?=\[)|(?<=[.!?])\s+", answer):
        named = [n for n in facts if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", sentence)]
        named.sort(key=sentence.index)
        said = _fact_words(sentence)
        if not named and not re.search(r"\d{4}-\d{2}-\d{2}|\d+ of \d+", sentence):
            # A sentence about models and no particular day: what each of them did this week.
            named = sorted((n for n, m in models.items() if m in sentence), key=lambda n: sentence.index(models[n]))
        if not named:
            scores = {n: sum(weight[w] for w in said & known) for n, known in words.items() if len(said & known) >= 2}
            best = max(scores, key=scores.__getitem__, default=None)
            named = [best] if best and scores[best] >= 0.5 else []
        picked.extend(name for name in named if name not in picked)
    return [facts[name] for name in picked[:6]]


def build_night_shift_agent(
    config: NightShiftConfig,
    *,
    runtime: APIRuntime | None = None,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
    session_id: str = "night-shift-daily",
    include_builtin_memory_tools: bool = False,
    instructions: str = MORNING_INSTRUCTIONS,
    tools: list[Any] | None = None,
) -> Agent[str, str]:
    """Instantiate the primary OpenMinion monitoring agent with its read-only tools (or the given ones)."""
    if tools is None:
        tools = build_night_shift_tools(config, db_path=db_path, http_client=http_client)
    if include_builtin_memory_tools:
        tools.extend(["memory_search", "memory_write"])
    return Agent(
        name="night-shift",
        agent_id="night-shift",
        session_id=session_id,
        instructions=instructions,
        tools=tools,
        runtime=runtime,
    )


@dataclass(frozen=True)
class AskOutcome:
    question: str
    answer: str
    used_model: bool
    grounding: GroundingResult
    session_id: str
    run_id: str | None = None
    telemetry: AgentTurnTelemetry | None = None
    error: str | None = None
    timeline_excerpt: dict[str, Any] | None = None


def _format_offline_ask_summary(facts: dict[str, str]) -> str:
    """The stored readings themselves, for --no-model and for a question the model did not answer."""
    metric_names = [key for _metric, key, _label, _fmt in ASK_FACT_METRICS]
    if not any(key in facts for key in metric_names):
        return "No stored Cortensor metrics yet. Run `night-shift collect` first."
    keep = [facts[key] for key in (*metric_names, "portal-probe-latest", "incidents") if key in facts]
    return "\n".join(["Stored readings:", *(f"- {fact}" for fact in keep)])


def _is_openminion_non_answer(text: str) -> bool:
    """True for an empty reply or one of OpenMinion's own canned replies instead of the model's answer."""
    low = text.lower()
    return (
        not text.strip()
        or is_openminion_freshness_refusal(text)
        or OPENMINION_CLARIFY_MARK in low
        or "closure judgment unavailable" in low
        or "turn marked unverified" in low
        # A tool call written out as text instead of being made (the verifier had the same on 13 Dec).
        or "default_api." in low
    )


def answer_operator_question(
    question: str,
    *,
    config: NightShiftConfig,
    db_path: Path | None = None,
    runtime: APIRuntime | None = None,
    home_root: Path | None = None,
    use_fallback_chain: bool = False,
    http_client: httpx.Client | None = None,
) -> AskOutcome:
    """Answer an operator question: the agent picks which stored facts answer it, and those facts are the answer."""
    clean_q = question.strip()
    target_db = db_path or config.db_path
    init_db(target_db)
    rt_root = home_root or target_db.parent.parent
    session_id = f"ask-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

    facts = stored_facts(config, db_path=target_db)

    # The facts are in the prompt and the agent has no tools, like the morning reporter. Measured on the VM on 16 Dec
    # with the same questions: six read tools made the model call two at once, which OpenMinion's entry step rejects
    # (one task_update per response), and with a single tool the freshness classifier still replaced answers with
    # its refusal. The opening line is the one that stopped those refusals for the morning report.
    prompt = (
        f"Summarise this stored snapshot (collected by Night Shift, dated "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC; everything needed is below, no lookup).\n"
        + "\n".join(f"[{name}] {fact}" for name, fact in facts.items())
        + f"\nReply with the names of the facts that answer this operator's note: {clean_q}"
    )

    used_model = False
    answer = ""
    run_id: str | None = None
    telemetry: AgentTurnTelemetry | None = None
    err_txt: str | None = None
    active_runtime = runtime
    owned_runtime: APIRuntime | None = None
    timeline_excerpt: dict[str, Any] | None = None

    def _run_ask(rt: APIRuntime, prov_name: str, mod_name: str) -> tuple[str, str | None, AgentTurnTelemetry]:
        nonlocal session_id
        out = _run_ask_once(rt, prov_name, mod_name)
        if _is_openminion_non_answer(out[0]):
            # The same one retry the morning report gets, in a fresh session.
            session_id = f"{session_id}-retry"
            out = _run_ask_once(rt, prov_name, mod_name)
        return out

    def _run_ask_once(rt: APIRuntime, prov_name: str, mod_name: str) -> tuple[str, str | None, AgentTurnTelemetry]:
        t0 = time.perf_counter()
        agent = build_night_shift_agent(
            config,
            runtime=rt,
            db_path=target_db,
            http_client=http_client,
            session_id=session_id,
            instructions=ASK_INSTRUCTIONS,
            tools=[],
        )
        res = agent.run(prompt, session_id=session_id, timeout_seconds=90.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        tel = extract_agent_telemetry(res, latency_ms=elapsed_ms, provider=prov_name, model=mod_name)
        return _unwrap_agent_text(res.text), res.run_id, tel

    try:
        if runtime is not None:
            prov, mod = config.active_openminion_provider_and_model()
            try:
                answer, run_id, telemetry = _run_ask(runtime, config.provider, mod)
                used_model = True
            except Exception as exc:
                capture_handled(exc, "agent.py:answer_operator_question")
                err_txt = f"{type(exc).__name__}: {exc}"
        elif use_fallback_chain:
            for prov, mod in config.build_provider_fallback_chain():
                sub_cfg = config.with_provider(prov, model=mod)
                cfg_path = sub_cfg.write_openminion_config(home_root=rt_root)
                rt: APIRuntime | None = None
                try:
                    rt = APIRuntime.from_config_path(str(cfg_path), home_root=rt_root)
                    answer, run_id, telemetry = _run_ask(rt, prov, mod)
                    used_model = True
                    owned_runtime = rt
                    active_runtime = rt
                    break
                except Exception as exc:
                    capture_handled(exc, "agent.py:answer_operator_question_chain")
                    if rt is not None:
                        rt.close()
                    err_txt = f"{type(exc).__name__}: {exc}"

        if _is_openminion_non_answer(answer):
            if answer:
                err_txt = f"openminion_non_answer: {answer.strip()[:200]}"
            used_model = False
            answer = _format_offline_ask_summary(facts)

        if used_model and ASK_NOT_RECORDED.lower() not in answer.lower():
            picked = facts_in_answer(answer, facts)
            if picked:
                answer = "\n".join(picked)
            else:
                err_txt = f"no_stored_fact_in_answer: {answer.strip()[:200]}"
                used_model = False
                answer = _format_offline_ask_summary(facts)
        elif used_model:
            answer = ASK_NOT_RECORDED
        grounding = verify_report_grounding(answer, {}, extra_values=numbers_in("\n".join(facts.values())), rel_tol=0.0)

        if active_runtime is not None and used_model:
            timeline_excerpt = capture_and_store_session_timeline(
                config,
                db_path=target_db,
                session_id=session_id,
                workflow="operator_ask",
                home_root=rt_root,
                reference_id=clean_q[:80],
                runtime=active_runtime,
            )
    finally:
        if owned_runtime is not None:
            owned_runtime.close()

    return AskOutcome(
        question=clean_q,
        answer=answer,
        used_model=used_model,
        grounding=grounding,
        session_id=session_id,
        run_id=run_id,
        telemetry=telemetry,
        error=err_txt,
        timeline_excerpt=timeline_excerpt,
    )


# The audit request stays one short sentence and the draft and numbers come from one read-only
# tool. OpenMinion's entry step turns the request into a task_update whose quoted conditions are
# capped at 1024 characters each. With the metrics JSON inline the model quoted it as a
# condition, the update failed validation ("string_too_long") and the entry answered "could not
# safely update the task conditions" instead of auditing: every day from 5 Dec, when the stored
# metrics grew past that size. The entry step also accepts only one task_update per response, and
# it adds the field to every tool, so two tools called in parallel are rejected too: one tool.
VERIFIER_REQUEST = (
    "Audit the stored report draft: call get_audit_inputs once, compare every number in the "
    "draft with the stored metrics, then reply starting with APPROVED:, CORRECTED:, or BLOCKED:."
)


def build_verifier_agent(
    *,
    runtime: APIRuntime | None = None,
    session_id: str = "night-shift-verifier",
    metrics_snapshot_json: str = "{}",
    draft_text: str = "",
) -> Agent[str, str]:
    """Instantiate the read-only numeric verifier subagent with draft and metric lookup tools."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_audit_inputs() -> str:
        """Return today's report draft and the exact stored Cortensor metrics and baselines from SQLite."""
        return f"REPORT DRAFT:\n{draft_text}\n\nSTORED METRICS AND BASELINES (JSON):\n{metrics_snapshot_json}"

    return Agent(
        name="verifier",
        agent_id="verifier",
        session_id=session_id,
        instructions=VERIFIER_INSTRUCTIONS,
        tools=[get_audit_inputs],
        runtime=runtime,
    )


# Report notes live in the agent's own memory scope, so every run of the
# night-shift agent (any session) can recall the previous morning's report.
MEMORY_SCOPE = "agent:night-shift"
MORNING_REPORT_KEY_PREFIX = "fact:morning_report_"


def _memory_service(runtime: APIRuntime) -> Any:
    assembly = runtime.resolve_memory_assembly()
    return getattr(assembly, "service", None) or getattr(assembly, "memory_service", None)


def record_memory_summary(
    runtime: APIRuntime | None,
    *,
    key: str,
    title: str,
    content: dict[str, Any],
) -> bool:
    """Persist qualitative operational state in OpenMinion memory.

    Numeric time-series stay in SQLite because OpenMinion memory caps facts
    (memory_max_facts=200) and targets semantic recall rather than 15-min rolling series.
    Returns True only when the record was written; any failure is reported.
    """
    if runtime is None:
        return False
    try:
        service = _memory_service(runtime)
        if service is None:
            raise RuntimeError("OpenMinion memory assembly exposes no memory service")
        service.write_record(
            scope=MEMORY_SCOPE,
            record_type="fact",
            key=key,
            title=title,
            content=content,
            tags=["morning_report"],
        )
        return True
    except Exception as exc:
        capture_handled(exc, "agent.py:record_memory_summary")
        return False


def read_previous_memory_summary(runtime: APIRuntime | None) -> str | None:
    """Recall the title of the newest morning-report note from OpenMinion memory."""
    if runtime is None:
        return None
    try:
        from openminion.modules.memory.interfaces import ListQueryOptions, RecordOrder

        service = _memory_service(runtime)
        if service is None:
            raise RuntimeError("OpenMinion memory assembly exposes no memory service")
        records = service.list(
            ListQueryOptions(
                scopes=[MEMORY_SCOPE],
                types=["fact"],
                limit=20,
                order_by=RecordOrder.UPDATED_AT_DESC,
            )
        )
        for rec in records or []:
            if str(getattr(rec, "key", "") or "").startswith(MORNING_REPORT_KEY_PREFIX):
                return str(getattr(rec, "title", "") or rec.key)
    except Exception as exc:
        capture_handled(exc, "agent.py:read_previous_memory_summary")
    return None


def previous_report_metrics(db_path: Path, *, report_date: str, now_utc: datetime) -> dict[str, float]:
    """Metric values to compare today's report against.

    "Since yesterday" means since the previous report went out, so the comparison
    uses the values stored at that report's time. Comparing with the last reading
    before midnight mixed windows: on 4 Dec it set 19 active nodes (both reports)
    against an 18 read at 23:55 and announced "1 more active node". Without an
    earlier report, the values from 24 hours ago are used; with no data that old,
    the result is empty and the report says it is the first day.
    """
    prev_report = get_previous_report(db_path, before_report_date=report_date)
    if prev_report is not None:
        return get_metrics_as_of(db_path, at_iso=str(prev_report["created_at"]))
    return get_metrics_as_of(db_path, at_iso=(now_utc - timedelta(hours=24)).isoformat())


def compute_yesterday_deltas(
    flat_metrics: dict[str, float],
    prev_metrics: dict[str, float],
) -> tuple[str, list[float]]:
    """Build an explicit 'What changed since yesterday' sentence + allowed delta values."""
    if not prev_metrics:
        return "What changed since yesterday: Baseline day (first recorded run).", []

    parts: list[str] = []
    allowed: list[float] = []
    for key, label in (
        ("dashboard.active_nodes_5m", "active nodes"),
        ("explorer.transactions_today", "tx today"),
        ("explorer.total_blocks", "blocks"),
    ):
        cur = flat_metrics.get(key)
        prev = prev_metrics.get(key)
        if cur is not None and prev is not None:
            delta = int(round(cur - prev))
            sign = "+" if delta > 0 else ""
            parts.append(f"{label} unchanged" if delta == 0 else f"{label} {sign}{delta}")
            allowed.extend([float(delta), float(abs(delta)), float(prev)])

    if not parts:
        return "What changed since yesterday: Insufficient prior metrics for diff.", []
    return f"What changed since yesterday: {', '.join(parts)}.", allowed


PROBE_ANSWERED_KEY = "portal_probe.models_answered_today"
PROBE_TRIED_KEY = "portal_probe.models_tried_today"


def add_probe_metrics(flat_metrics: dict[str, float], runs_dir: Path, report_date: str) -> None:
    """Put today's portal probe (how many models really answered) next to the stored metrics.

    The portal's own health endpoint said "ok" on 7 Dec while three of the four probed models
    gave no answer, and the report printed only the "ok". With these two values in the metric
    set, the report states both, and the grounding scan and the verifier can check them.
    """
    from night_shift.portal_probe import load_probe_history

    for day in load_probe_history(runs_dir, days=2).get("days") or []:
        if day.get("date") == report_date and day.get("results"):
            results = list(day["results"].values())
            flat_metrics[PROBE_TRIED_KEY] = float(len(results))
            flat_metrics[PROBE_ANSWERED_KEY] = float(sum(1 for r in results if r.get("ok")))


def portal_report_line(flat_metrics: dict[str, float]) -> str | None:
    """The report's Portal line, built from stored values only."""
    portal_ok = flat_metrics.get("portal.healthy")
    if portal_ok is None:
        return None
    state = "ok" if portal_ok >= 1.0 else "degraded"
    tracked_sess = flat_metrics.get("portal.tracked_sessions")
    sess_note = f", {int(tracked_sess)} sessions" if tracked_sess is not None else ""
    line = f"- Portal: health check {state}{sess_note}"
    tried = flat_metrics.get(PROBE_TRIED_KEY)
    answered = flat_metrics.get(PROBE_ANSWERED_KEY)
    if tried and answered is not None:
        line += f"; model probe today: {int(answered)} of {int(tried)} models answered"
    return line + "."


def apply_portal_line(text: str, line: str | None) -> str:
    """Replace the draft's Portal line with the stored-value line (or add it before the
    'What changed' line), so the model cannot drop or soften the probe result."""
    if not line or not text.strip():
        return text
    rows = text.splitlines()
    for i, row in enumerate(rows):
        if row.strip().startswith("- Portal:"):
            rows[i] = line
            return "\n".join(rows)
    for i, row in enumerate(rows):
        if row.strip().startswith("What changed since yesterday:"):
            rows.insert(i, line)
            return "\n".join(rows)
    return text


_FIXED_METRIC_PREFIXES = ("- Chain:", "- Block time:", "- Nodes:", "- Portal:")
_SCI_NOTATION = re.compile(r"\d[eE][-+]?\d")
_REPEATS_FIXED_LINE = re.compile(r"since yesterday|\bincidents?\b", re.I)
MAX_OPTIONAL_METRIC_LINES = 2


def apply_fixed_lines(text: str, portal_line: str | None, yesterday_line: str, incidents_line: str) -> str:
    """Put the stored-value lines into the model's draft: the Portal line, and the
    'What changed since yesterday:' and 'Incidents:' lines, which Night Shift computes in full
    from stored values. On 8 Dec the model's draft (with the right numbers) stopped after the
    Portal line, failed the layout check and the deterministic report was sent instead.
    Any version of those two lines the model wrote is replaced, so it cannot reword them either."""
    if not text.strip():
        return text
    rows = [
        r for r in text.splitlines()
        if not r.strip().startswith(("What changed since yesterday:", "Incidents:"))
        # An optional extra line in scientific notation is dropped, as the instructions ask: on
        # 8 Dec a draft the verifier approved carried "- Network utilization: 4.53...e-08%".
        and not (
            r.strip().startswith("- ")
            and not r.strip().startswith(_FIXED_METRIC_PREFIXES)
            and _SCI_NOTATION.search(r)
        )
    ]
    takeaway_line: str | None = None
    without_takeaway: list[str] = []
    for r in rows:
        if r.strip().startswith("Takeaway:"):
            if takeaway_line is None:
                takeaway_line = r.strip()
            continue
        without_takeaway.append(r)
    rows = without_takeaway
    # On 16 Dec 2026 the model also wrote the changes and the incident status as metric lines
    # ("- Transactions today +104 since yesterday.", "- No incidents reported."); the stored lines
    # at the end already say both, so those repeats are dropped.
    rows = [
        r for r in rows
        if not (
            r.strip().startswith("- ")
            and not r.strip().startswith(_FIXED_METRIC_PREFIXES)
            and _REPEATS_FIXED_LINE.search(r)
        )
    ]
    # The instructions allow one or two optional metric lines. On 13 Dec 2026 the model added three
    # (gas price, node versions, total transactions); seven metric lines failed the layout check and
    # the deterministic report went out. Optional lines beyond the first two are dropped.
    optional_seen = 0
    kept: list[str] = []
    for r in rows:
        if r.strip().startswith("- ") and not r.strip().startswith(_FIXED_METRIC_PREFIXES):
            optional_seen += 1
            if optional_seen > MAX_OPTIONAL_METRIC_LINES:
                continue
        kept.append(r)
    rows = kept
    while rows and not rows[-1].strip():
        rows.pop()
    tail = [yesterday_line, incidents_line]
    if takeaway_line:
        tail.append(takeaway_line)
    if rows and rows[-1].strip().startswith("Status:"):
        rows[-1:-1] = tail
    else:
        rows.extend(tail)
    return apply_portal_line("\n".join(rows), portal_line)


def format_grounded_fallback_report(
    report_date: str,
    flat_metrics: dict[str, float],
    *,
    yesterday_line: str = "What changed since yesterday: Baseline day (first recorded run).",
    incidents_line: str = "Incidents: None in the last 24 hours.",
    status_url: str = "",
) -> str:
    """Deterministic phone-friendly morning report built strictly from stored metrics."""
    blocks = flat_metrics.get("explorer.total_blocks")
    tx_today = flat_metrics.get("explorer.transactions_today")
    block_ms = flat_metrics.get("explorer.average_block_time_ms")
    active_nodes = flat_metrics.get("dashboard.active_nodes_5m")
    total_nodes = flat_metrics.get("dashboard.total_nodes_registered")
    lines = [f"Cortensor Night Shift — {report_date}"]
    if blocks is not None and tx_today is not None:
        lines.append(f"- Chain: {int(blocks)} blocks, {int(tx_today)} tx today.")
    if block_ms is not None:
        lines.append(f"- Block time: {round(block_ms / 1000.0, 2):g}s avg.")
    if active_nodes is not None and total_nodes is not None:
        lines.append(f"- Nodes: {int(active_nodes)} active / {int(total_nodes)} registered.")
    p_line = portal_report_line(flat_metrics)
    if p_line:
        lines.append(p_line)
    if len(lines) == 1:
        lines.append("- No stored metrics available yet.")
    lines.append(yesterday_line)
    lines.append(incidents_line)
    if status_url.strip():
        lines.append(f"Status: {status_url.strip()}")
    return "\n".join(lines[:9])


def is_phone_report_format(text: str, report_date: str) -> bool:
    """True when a report has the fixed Telegram layout: title with date, '- ' metric lines,
    then the 'What changed since yesterday:' and 'Incidents:' lines (optional 'Takeaway:' and 'Status:' last)."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not 5 <= len(lines) <= 11:
        return False
    if not (lines[0].startswith("Cortensor Night Shift") and report_date in lines[0]):
        return False
    body = lines[1:]
    if body and body[-1].startswith("Status:"):
        body = body[:-1]
    if body and body[-1].startswith("Takeaway:"):
        body = body[:-1]
    if len(body) < 4 or not body[-2].startswith("What changed since yesterday:") or not body[-1].startswith("Incidents:"):
        return False
    metric_lines = body[:-2]
    return 2 <= len(metric_lines) <= 6 and all(ln.startswith("- ") for ln in metric_lines)


_LINE_BINDINGS = (
    # (regex on one report line, metric for each captured number)
    (r"^- Chain:\s*([\d,]+)\s+blocks,\s*([\d,]+)\s+tx today", ("explorer.total_blocks", "explorer.transactions_today")),
    (r"^- Nodes:\s*([\d,]+)\s+active\s*/\s*([\d,]+)\s+registered", ("dashboard.active_nodes_5m", "dashboard.total_nodes_registered")),
)


def report_lines_match_metrics(text: str, flat_metrics: dict[str, float]) -> list[str]:
    """Each fixed report line must carry its own metric, not just any stored number.

    The grounding scan only asks whether a number exists somewhere in the store. On 4 Dec the
    model wrote the latest block height (3,150,413) on the 'Chain: ... blocks' line, which is
    meant to show total blocks (3,148,918); both numbers were stored, so the scan passed and the
    next day's 'blocks +' delta looked wrong against it. Returns the mismatches found.
    """
    problems: list[str] = []
    for line in text.splitlines():
        for pattern, keys in _LINE_BINDINGS:
            m = re.match(pattern, line.strip())
            if not m:
                continue
            for raw, key in zip(m.groups(), keys):
                want = flat_metrics.get(key)
                got = float(raw.replace(",", ""))
                if want is not None and int(round(want)) != int(round(got)):
                    problems.append(f"{key}: line says {int(got)}, stored {int(round(want))}")
    return problems


DATE_MASK = "<REPORT_DATE>"


def restore_masked_date(text: str, draft_text: str) -> str:
    """Put the draft's date back where the verifier kept the mask. On a VM rerun with the 12 Dec 2026
    data the verifier answered CORRECTED with the draft unchanged except the title, which still
    read "Cortensor Night Shift — <REPORT_DATE>"; the layout check then rejected it."""
    dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", draft_text))
    if DATE_MASK in text and len(dates) == 1:
        return text.replace(DATE_MASK, dates.pop())
    return text


def verify_morning_report_with_subagent(
    draft_text: str,
    *,
    flat_metrics: dict[str, float],
    baselines_summary: dict[str, dict[str, float]],
    extra_values: list[float],
    runtime: APIRuntime | None,
    session_id: str,
    grounding: GroundingResult,
) -> VerifierOutcome:
    """Run a second OpenMinion Verifier agent to audit draft claims against stored metrics."""
    if runtime is None:
        return VerifierOutcome(
            ran=False,
            verdict="skipped",
            reason="No active runtime for verifier subagent.",
            corrected=False,
            original_body=draft_text,
            final_body=draft_text,
        )

    # Dates are not metrics; mask them so the verifier does not judge the title's digits.
    scrubbed_draft = mask_iso_dates(draft_text, DATE_MASK)
    verifier = build_verifier_agent(
        runtime=runtime,
        session_id=f"{session_id}-verifier",
        metrics_snapshot_json=json.dumps({"metrics": flat_metrics, "baselines": baselines_summary}, sort_keys=True),
        draft_text=(
            f"{scrubbed_draft}\n\n"
            f"Numeric grounding scan: ok={grounding.ok}, ungrounded_tokens={grounding.ungrounded_numbers}"
        ),
    )
    prompt = VERIFIER_REQUEST
    t0 = time.perf_counter()
    try:
        res = verifier.run(prompt, session_id=f"{session_id}-verifier", timeout_seconds=90.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        reply = _unwrap_agent_text(res.text)
        v_tel = extract_agent_telemetry(res, latency_ms=elapsed_ms, provider="verifier", model="verifier")
        toks = v_tel.tokens
        calls = v_tel.llm_calls_count
    except Exception as exc:
        capture_handled(exc, "agent.py:447")
        return VerifierOutcome(
            ran=True,
            verdict="error",
            reason=f"{type(exc).__name__}: {exc}",
            corrected=False,
            original_body=draft_text,
            final_body=draft_text,
        )

    upper = reply.upper()
    if upper.startswith("CORRECTED:"):
        candidate = restore_masked_date(reply.split(":", 1)[1].strip(), draft_text)
        re_ground = verify_report_grounding(candidate, flat_metrics, extra_values=extra_values)
        if candidate and re_ground.ok:
            return VerifierOutcome(
                ran=True,
                verdict="corrected",
                reason="Verifier rewrote draft to remove ungrounded claims.",
                corrected=True,
                original_body=draft_text,
                final_body=candidate,
                run_id=res.run_id,
                tokens=toks,
                llm_calls_count=calls,
            )
        # The verifier found a problem but its rewrite is not grounded either: keep the draft out
        # (the caller sends the deterministic report) and record it as a block, not as noise.
        return VerifierOutcome(
            ran=True,
            verdict="blocked",
            reason=f"correction rejected, ungrounded numbers {re_ground.ungrounded_numbers[:5]}"
            if candidate
            else "correction was empty",
            corrected=False,
            original_body=draft_text,
            final_body=draft_text,
            run_id=res.run_id,
            tokens=toks,
            llm_calls_count=calls,
        )
    if upper.startswith("BLOCKED:"):
        return VerifierOutcome(
            ran=True,
            verdict="blocked",
            reason=reply.split(":", 1)[1].strip(),
            corrected=False,
            original_body=draft_text,
            final_body=draft_text,
            run_id=res.run_id,
            tokens=toks,
            llm_calls_count=calls,
        )
    if upper.startswith("APPROVED:"):
        return VerifierOutcome(
            ran=True,
            verdict="approved",
            reason=reply.split(":", 1)[1].strip(),
            corrected=False,
            original_body=draft_text,
            final_body=draft_text,
            run_id=res.run_id,
            tokens=toks,
            llm_calls_count=calls,
        )
    # A reply without a verdict prefix is not an approval: record it as unparsed so the caller
    # falls back to the deterministic report and the run log shows what happened.
    return VerifierOutcome(
        ran=True,
        verdict="unparsed",
        reason=reply[:240] or "Verifier returned an empty reply.",
        corrected=False,
        original_body=draft_text,
        final_body=draft_text,
        run_id=res.run_id,
        tokens=toks,
        llm_calls_count=calls,
    )


PORTAL_COMPARE_TIMEOUT_SECONDS = 300.0


def run_portal_side_by_side_comparison(
    config: NightShiftConfig,
    *,
    prompt: str,
    flat_metrics: dict[str, float],
    extra_values: list[float],
    primary_latency_ms: float,
    home_root: Path,
    session_id: str,
    portal_runtime: APIRuntime | None = None,
) -> PortalComparisonOutcome:
    """When CORTENSOR_API_KEY is configured, run a side-by-side Portal inference turn for telemetry."""
    if not config.cortensor_api_key.strip():
        return PortalComparisonOutcome(
            enabled=False,
            ran=False,
            portal_ok=False,
            portal_latency_ms=0.0,
            portal_grounding_ok=False,
            primary_latency_ms=primary_latency_ms,
            portal_error="CORTENSOR_API_KEY not set",
        )

    own_rt = portal_runtime is None
    rt = portal_runtime
    if rt is None:
        portal_cfg = config.with_provider("cortensor-portal")
        # The provider's own request timeout defaults to 120 s. On 11 and 12 Dec 2026 two Portal
        # requests in a row stopped at 120 s each and the turn failed at about 245 s, inside its
        # 300 s budget. The turn budget is now the only limit, so the turn still ends by 300 s.
        cfg_path = portal_cfg.write_openminion_config(
            home_root=home_root, timeout_seconds=int(PORTAL_COMPARE_TIMEOUT_SECONDS)
        )
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=home_root)

    t0 = time.perf_counter()
    try:
        portal_agent = Agent(
            name="night-shift-portal-compare",
            agent_id="night-shift",
            session_id=f"{session_id}-portal",
            instructions=MORNING_INSTRUCTIONS,
            tools=[],
            runtime=rt,
        )
        # One OpenMinion turn makes three model calls and Portal takes about 40 s per call, so 120 s
        # never fitted (5 to 9 Dec). The turn now runs after the report is sent, so it can take longer.
        res = portal_agent.run(prompt, session_id=f"{session_id}-portal", timeout_seconds=PORTAL_COMPARE_TIMEOUT_SECONDS)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        ground = verify_report_grounding(res.text.strip(), flat_metrics, extra_values=extra_values)
        tel = extract_agent_telemetry(res, latency_ms=elapsed_ms, provider="cortensor-portal", model=config.cortensor_model)
        return PortalComparisonOutcome(
            enabled=True,
            ran=True,
            portal_ok=True,
            portal_latency_ms=elapsed_ms,
            portal_grounding_ok=ground.ok,
            primary_latency_ms=primary_latency_ms,
            portal_tokens=tel.tokens,
        )
    except Exception as exc:
        # A Portal turn that runs out of time is the measurement this comparison exists for:
        # it goes to the run log and the status page. Anything else is a fault and is reported.
        if type(exc).__name__ != "TurnTimeoutError":
            capture_handled(exc, "agent.py:563")
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return PortalComparisonOutcome(
            enabled=True,
            ran=True,
            portal_ok=False,
            portal_latency_ms=elapsed_ms,
            portal_grounding_ok=False,
            primary_latency_ms=primary_latency_ms,
            portal_error=f"{type(exc).__name__}: {exc}",
        )
    finally:
        if own_rt and rt is not None:
            rt.close()


def generate_morning_report(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    runtime: APIRuntime | None = None,
    telegram_client: httpx.Client | None = None,
    send_telegram: bool = True,
    now_local: datetime | None = None,
    allow_fallback_on_provider_error: bool = False,
    home_root: Path | None = None,
    use_fallback_chain: bool = False,
    compare_portal_runtime: APIRuntime | None = None,
    force_portal_compare: bool = False,
) -> MorningReportOutcome:
    """Generate, ground-check, verify via subagent, store, and optionally send the morning report."""
    target_db = db_path or config.db_path
    init_db(target_db)
    tz = ZoneInfo(config.timezone)
    local_dt = now_local or datetime.now(tz)
    report_date = local_dt.strftime("%Y-%m-%d")

    latest = get_latest_metrics(target_db)
    flat_metrics = {k: float(v["value"]) for k, v in latest.items()}
    add_probe_metrics(flat_metrics, config.runs_dir, report_date)
    p_line = portal_report_line(flat_metrics)

    extra_values: list[float] = []
    baselines_summary: dict[str, dict[str, float]] = {}
    for key in (
        "dashboard.active_nodes_5m",
        "explorer.average_block_time_ms",
        "explorer.transactions_today",
        "portal.tracked_sessions",
    ):
        b = compute_metric_baseline(target_db, key)
        if b is not None:
            baselines_summary[key] = b
            extra_values.extend([b["mean"], b["min"], b["max"]])

    prev_metrics = previous_report_metrics(target_db, report_date=report_date, now_utc=local_dt.astimezone(timezone.utc))
    yesterday_line, delta_values = compute_yesterday_deltas(flat_metrics, prev_metrics)
    extra_values.extend(delta_values)

    # Incidents expire from the approval queue after an hour, so the morning report counts every
    # incident drafted in the last 24 hours, whatever its approval status.
    since_iso = (local_dt.astimezone(timezone.utc) - timedelta(hours=INCIDENT_LOOKBACK_HOURS)).isoformat()
    recent_inc = [i for i in list_incidents(target_db) if str(i.get("created_at") or "") >= since_iso]
    if recent_inc:
        latest_inc = recent_inc[0]
        incidents_line = (
            f"Incidents: {len(recent_inc)} in the last {INCIDENT_LOOKBACK_HOURS} hours "
            f"(latest: {latest_inc['metric_name']} — {str(latest_inc['summary']).rstrip('.')})."
        )
        # The summary is written by Night Shift from stored values; its numbers are grounded facts.
        extra_values.append(float(len(recent_inc)))
        extra_values.extend(numbers_in(str(latest_inc["summary"])))
    else:
        incidents_line = f"Incidents: None in the last {INCIDENT_LOOKBACK_HOURS} hours."
    extra_values.append(float(INCIDENT_LOOKBACK_HOURS))

    last_rep = get_last_report(target_db)
    mem_hint: str | None = read_previous_memory_summary(runtime)

    def _build_prompt(hint: str | None) -> str:
        return (
            report_prompt_opening(report_date, config.timezone)
            + f"Stored Cortensor metrics:\n{json.dumps(prompt_metrics(flat_metrics), indent=2, sort_keys=True)}\n"
            f"Rolling baselines:\n{json.dumps(baselines_summary, indent=2, sort_keys=True)}\n"
            f"Delta hint: {yesterday_line}\n"
            f"Incidents hint: {incidents_line}\n"
            f"{('Portal line (copy it word for word): ' + p_line + chr(10)) if p_line else ''}"
            f"Previous report date: {last_rep['report_date'] if last_rep else 'none'}.\n"
            + (f"Memory continuity hint: {hint}\n" if hint else "")
            + (f"Public status URL: {config.public_status_url}\n" if config.public_status_url else "")
            + "Write 7 to 9 concise phone-friendly lines in the layout above, using ONLY numbers above."
        )

    prompt = _build_prompt(mem_hint)

    session_id = f"morning-{report_date}"
    run_id: str | None = None
    used_model = False
    draft_text = ""
    model_error: str | None = None
    telemetry: AgentTurnTelemetry | None = None
    fallback_chain_log: list[dict[str, Any]] = []
    fallback_switches = 0
    active_runtime = runtime
    owned_runtime: APIRuntime | None = None

    def _run_on_runtime(
        rt: APIRuntime, prov_name: str, mod_name: str, sid: str | None = None
    ) -> tuple[str, str | None, AgentTurnTelemetry]:
        nonlocal mem_hint, prompt
        if mem_hint is None:
            recalled = read_previous_memory_summary(rt)
            if recalled:
                mem_hint = recalled
                prompt = _build_prompt(mem_hint)
        t0 = time.perf_counter()
        turn_sid = sid or session_id
        agent = Agent(
            name="night-shift",
            agent_id="night-shift",
            session_id=turn_sid,
            instructions=MORNING_INSTRUCTIONS,
            tools=[],
            runtime=rt,
        )
        res = agent.run(prompt, session_id=turn_sid, timeout_seconds=120.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        tel = extract_agent_telemetry(res, latency_ms=elapsed_ms, provider=prov_name, model=mod_name)
        return _report_from_reporter_text(res.text), res.run_id, tel

    try:
        if runtime is not None:
            prov, mod = config.active_openminion_provider_and_model()
            try:
                draft_text, run_id, telemetry = _run_on_runtime(runtime, config.provider, mod)
                used_model = True
                fallback_chain_log.append({"provider": config.provider, "model": mod, "ok": True, "latency_ms": telemetry.latency_ms})
            except Exception as exc:
                capture_handled(exc, "agent.py:675")
                model_error = f"{type(exc).__name__}: {exc}"
                fallback_chain_log.append({"provider": config.provider, "model": mod, "ok": False, "error": model_error})
                if not allow_fallback_on_provider_error:
                    raise
                draft_text = format_grounded_fallback_report(
                    report_date,
                    flat_metrics,
                    yesterday_line=yesterday_line,
                    incidents_line=incidents_line,
                    status_url=config.public_status_url,
                )
        elif use_fallback_chain:
            rt_root = (home_root or Path.cwd())
            for idx, (prov, mod) in enumerate(config.build_provider_fallback_chain()):
                sub_cfg = config.with_provider(prov, model=mod)
                cfg_path = sub_cfg.write_openminion_config(home_root=rt_root)
                rt: APIRuntime | None = None
                try:
                    rt = APIRuntime.from_config_path(str(cfg_path), home_root=rt_root)
                    draft_text, run_id, telemetry = _run_on_runtime(rt, prov, mod)
                    used_model = True
                    fallback_switches = idx
                    fallback_chain_log.append({"provider": prov, "model": mod, "ok": True, "latency_ms": telemetry.latency_ms})
                    owned_runtime = rt
                    active_runtime = rt
                    break
                except Exception as exc:
                    capture_handled(exc, "agent.py:702")
                    if rt is not None:
                        rt.close()
                    err_txt = f"{type(exc).__name__}: {exc}"
                    model_error = err_txt
                    fallback_chain_log.append({"provider": prov, "model": mod, "ok": False, "error": err_txt})
            if not used_model:
                fallback_switches = len(fallback_chain_log)
                draft_text = format_grounded_fallback_report(
                    report_date,
                    flat_metrics,
                    yesterday_line=yesterday_line,
                    incidents_line=incidents_line,
                    status_url=config.public_status_url,
                )
        else:
            draft_text = format_grounded_fallback_report(
                report_date,
                flat_metrics,
                yesterday_line=yesterday_line,
                incidents_line=incidents_line,
                status_url=config.public_status_url,
            )

        reporter_refusals: list[str] = []
        refused_twice = False
        if used_model and is_openminion_freshness_refusal(draft_text):
            # Not a report: OpenMinion's freshness guard answered instead of the model. Sending it
            # to the verifier only produced "the report draft is missing" (8 Dec). Retry once in a
            # fresh session; if the guard answers again, use the deterministic report.
            reporter_refusals.append(draft_text.strip()[:300])
            capture_problem(
                "reporter: OpenMinion freshness guard replaced the draft: " + draft_text.strip()[:200],
                "agent.py:reporter_freshness_refusal",
                level="warning",
            )
            ok_entries = [e for e in fallback_chain_log if e.get("ok")]
            last_ok = ok_entries[-1] if ok_entries else {"provider": config.provider, "model": ""}
            retry_error: str | None = None
            if active_runtime is not None:
                try:
                    draft_text, retry_run_id, telemetry = _run_on_runtime(
                        active_runtime,
                        str(last_ok.get("provider") or config.provider),
                        str(last_ok.get("model") or ""),
                        sid=f"{session_id}-retry",
                    )
                    run_id = retry_run_id or run_id
                except Exception as exc:
                    capture_handled(exc, "agent.py:reporter_refusal_retry")
                    retry_error = f"{type(exc).__name__}: {exc}"
            if is_openminion_freshness_refusal(draft_text) or retry_error:
                if is_openminion_freshness_refusal(draft_text):
                    reporter_refusals.append(draft_text.strip()[:300])
                refused_twice = True
                model_error = retry_error or "OpenMinion freshness guard refused the reporter turn twice"
                draft_text = format_grounded_fallback_report(
                    report_date,
                    flat_metrics,
                    yesterday_line=yesterday_line,
                    incidents_line=incidents_line,
                    status_url=config.public_status_url,
                )

        draft_text = apply_fixed_lines(draft_text, p_line, yesterday_line, incidents_line)
        grounding = verify_report_grounding(
            draft_text, flat_metrics, extra_values=extra_values
        )

        if not grounding.ok and active_runtime is not None and not refused_twice:
            # A fresh session and the same prompt: on 9 Dec 2026 a repair turn in the report's own
            # session, carrying the whole metric JSON, came back as OpenMinion action syntax.
            retry_prompt = (
                prompt
                + f"\nYour previous draft used numbers that are not in the data above: {grounding.ungrounded_numbers}. "
                "Write the report again. Copy every number exactly as it appears above; do not convert units, "
                "round differently or compute percentages."
            )
            try:
                retry_agent = Agent(
                    name="night-shift",
                    agent_id="night-shift",
                    session_id=f"{session_id}-repair",
                    instructions=MORNING_INSTRUCTIONS,
                    tools=[],
                    runtime=active_runtime,
                )
                retry_res = retry_agent.run(
                    retry_prompt, session_id=f"{session_id}-repair", timeout_seconds=120.0
                )
                draft_text = apply_fixed_lines(
                    _report_from_reporter_text(retry_res.text), p_line, yesterday_line, incidents_line
                )
                run_id = retry_res.run_id or run_id
                grounding = verify_report_grounding(
                    draft_text, flat_metrics, extra_values=extra_values
                )
            except Exception as exc:
                capture_handled(exc, "agent.py:753")
                model_error = f"{type(exc).__name__}: {exc}"

        if refused_twice:
            # Nothing from the model to audit: the deterministic report is built from stored numbers.
            verifier_outcome = VerifierOutcome(
                ran=False,
                verdict="skipped",
                reason="The reporter returned OpenMinion's freshness refusal twice; the deterministic report was used.",
                corrected=False,
                original_body=draft_text,
                final_body=draft_text,
            )
        else:
            verifier_outcome = verify_morning_report_with_subagent(
                draft_text,
                flat_metrics=flat_metrics,
                baselines_summary=baselines_summary,
                extra_values=extra_values,
                runtime=active_runtime,
                session_id=session_id,
                grounding=grounding,
            )
        if verifier_outcome.verdict == "unparsed":
            # A reply without a verdict says nothing about the draft, so the audit runs once more in
            # a fresh session. Seen so far: OpenMinion's task-entry clarification (5 and 6 Dec), "the
            # report draft is missing" without a tool call (8 Dec), and on 13 Dec 2026 the model's
            # own function-call syntax as plain text ("<ctrl42>call print(default_api.get_audit_inputs(...")
            # with no tool request, so the turn ended in 2.8 s without auditing anything.
            verifier_outcome = verify_morning_report_with_subagent(
                draft_text,
                flat_metrics=flat_metrics,
                baselines_summary=baselines_summary,
                extra_values=extra_values,
                runtime=active_runtime,
                session_id=f"{session_id}-retry",
                grounding=grounding,
            )
        if verifier_outcome.corrected:
            draft_text = apply_fixed_lines(verifier_outcome.final_body, p_line, yesterday_line, incidents_line)
            grounding = verify_report_grounding(
                draft_text, flat_metrics, extra_values=extra_values
            )

        # Send model text only when the verifier explicitly approved or corrected it and it keeps the
        # fixed layout; otherwise send the deterministic report built from the same stored numbers.
        format_fallback: str | None = None
        if used_model:
            if refused_twice:
                format_fallback = "OpenMinion freshness refusal on both tries"
            elif not grounding.ok:
                format_fallback = f"ungrounded numbers {grounding.ungrounded_numbers[:5]}"
            elif verifier_outcome.ran and verifier_outcome.verdict not in {"approved", "corrected"}:
                format_fallback = f"verifier verdict {verifier_outcome.verdict}"
            elif not is_phone_report_format(draft_text, report_date):
                format_fallback = "model draft did not keep the report layout"
            elif mismatches := report_lines_match_metrics(draft_text, flat_metrics):
                format_fallback = f"line carries the wrong metric: {mismatches[:3]}"
        if format_fallback:
            draft_text = format_grounded_fallback_report(
                report_date,
                flat_metrics,
                yesterday_line=yesterday_line,
                incidents_line=incidents_line,
                status_url=config.public_status_url,
            )
            grounding = verify_report_grounding(draft_text, flat_metrics, extra_values=extra_values)

        # The verifier's verdict is about the model's draft. When that draft was replaced by the
        # deterministic report (format_fallback), the verdict no longer applies to what is sent.
        model_text_sent = used_model and format_fallback is None
        can_send = grounding.ok and not (model_text_sent and verifier_outcome.verdict == "blocked")
        delivery: TelegramDeliveryResult | None = None
        if can_send and send_telegram:
            delivery = send_telegram_message(
                draft_text,
                bot_token=config.telegram_bot_token,
                chat_id=config.telegram_chat_id,
                client=telegram_client,
            )

        # The Portal side-by-side turn runs after the report is sent, so a slow Portal turn
        # never delays the morning report.
        portal_cmp: PortalComparisonOutcome | None = None
        if force_portal_compare or (config.cortensor_api_key.strip() and compare_portal_runtime is not None):
            portal_cmp = run_portal_side_by_side_comparison(
                config,
                prompt=prompt,
                flat_metrics=flat_metrics,
                extra_values=extra_values,
                primary_latency_ms=telemetry.latency_ms if telemetry else 0.0,
                home_root=home_root or Path.cwd(),
                session_id=session_id,
                portal_runtime=compare_portal_runtime,
            )

        timeline_excerpt: dict[str, Any] | None = None
        if active_runtime is not None:
            timeline_excerpt = capture_and_store_session_timeline(
                config,
                db_path=target_db,
                session_id=session_id,
                workflow="morning_report",
                home_root=home_root or Path.cwd(),
                reference_id=report_date,
                runtime=active_runtime,
            )

        save_report(
            target_db,
            created_at=utc_now_iso(),
            report_date=report_date,
            body=draft_text,
            grounding_ok=can_send,
            grounding_details={
                "checked_numbers": grounding.checked_numbers,
                "ungrounded_numbers": grounding.ungrounded_numbers,
                "used_model": used_model,
                "run_id": run_id,
                "model_error": model_error,
                "telemetry": telemetry.__dict__ if telemetry else None,
                "verifier": verifier_outcome.__dict__,
                "fallback_switches": fallback_switches,
                "fallback_chain": fallback_chain_log,
                "template_used_because": format_fallback,
                "reporter_refusals": reporter_refusals,
                "portal_comparison": portal_cmp.__dict__ if portal_cmp else None,
                "timeline_closure": timeline_excerpt.get("turn_closure") if timeline_excerpt else None,
                "memory_hint_read": mem_hint,
            },
            delivered=bool(delivery and delivery.ok),
            delivery_target=config.telegram_chat_id if (delivery and delivery.ok) else None,
        )

        if can_send:
            record_memory_summary(
                active_runtime,
                key=f"fact:morning_report_{report_date}",
                title=f"Morning report {report_date}",
                content={"date": report_date, "body": draft_text},
            )
    finally:
        if owned_runtime is not None:
            owned_runtime.close()

    return MorningReportOutcome(
        report_date=report_date,
        body=draft_text,
        grounding=grounding,
        delivery=delivery,
        used_model=used_model,
        session_id=session_id,
        run_id=run_id,
        error=model_error,
        telemetry=telemetry,
        verifier=verifier_outcome,
        portal_comparison=portal_cmp,
        fallback_switches=fallback_switches,
        fallback_chain=fallback_chain_log,
        timeline_excerpt=timeline_excerpt,
        template_used_because=format_fallback,
        reporter_refusals=reporter_refusals,
        memory_hint_read=mem_hint,
    )


def register_openminion_collection_task(
    runtime: APIRuntime,
    *,
    interval_minutes: int = 15,
) -> dict[str, Any]:
    """Inspect OpenMinion scheduler readiness and return schedule specification."""
    readiness = runtime.scheduler_readiness()
    return {
        "task_id": "night-shift-collect-15m",
        "cadence": f"every {interval_minutes}m",
        "scheduler_readiness": readiness,
    }


def run_collection_cycle(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
) -> list[CollectorResult]:
    target_db = db_path or config.db_path
    init_db(target_db)
    return run_all_collectors(config, db_path=target_db, client=http_client)


def probe_cortensor_trust_layer(
    config: NightShiftConfig,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Probe Corgent/Bardiel public /validate endpoints to document live trust-layer availability."""
    candidates = [
        f"{config.cortensor_base_url.rstrip('/')}/validate",
        "https://api.cortensor.app/validate",
        "https://www.bardiel.tech/api/validate",
    ]
    own = http_client is None
    client = http_client or httpx.Client(timeout=8.0, follow_redirects=True)
    probed: list[dict[str, Any]] = []
    any_callable = False
    try:
        for url in candidates:
            try:
                r = client.post(url, json={"claim": "cortensor network check"})
                ctype = r.headers.get("content-type", "")
                callable_json = r.status_code == 200 and "application/json" in ctype.lower()
                if callable_json:
                    any_callable = True
                probed.append(
                    {
                        "url": url,
                        "status_code": r.status_code,
                        "content_type": ctype,
                        "callable_without_auth": callable_json,
                        "snippet": r.text[:140],
                    }
                )
            except httpx.HTTPError as exc:
                capture_handled(exc, "agent.py:915")
                probed.append(
                    {
                        "url": url,
                        "status_code": None,
                        "content_type": None,
                        "callable_without_auth": False,
                        "snippet": f"{type(exc).__name__}: {exc}",
                    }
                )
    finally:
        if own:
            client.close()

    return {
        "checked_at": utc_now_iso(),
        "public_validation_available": any_callable,
        "probed": probed,
        "finding": (
            "Public Corgent/Bardiel /validate endpoint responded with JSON."
            if any_callable
            else "No unauthenticated public /validate JSON endpoint exists today (`api.cortensor.app/v1/validate` returns 404 JSON, `api.cortensor.app/validate` returns 404 nginx, `bardiel.tech/api/validate` POST returns 404 HTML). Corgent validation requires authenticated router access + PoI session; deterministic SQLite numeric grounding + OpenMinion Verifier subagent enforce claim verification locally."
        ),
    }
