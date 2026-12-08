# What We Learned — RegimeDesk on OpenMinion 0.1.25

Actionable feedback from building a three-phase, tool-using,
approval-gated agent. Ordered by how much time each item cost us.

## 1. Offline testing needs a first-class path

The single biggest time sink was discovering that the built-in
`StubProvider` cannot be selected from config
(`Unknown provider 'stub'`), and that `echo` cannot emit tool calls.
We built a deterministic OpenAI-compatible endpoint and a rule-based
"brain" that answers the runtime's internal calls (freshness routing,
closure judgment) as well as the main loop. That worked well — our
integration tests run the real runtime end-to-end at $0 — but every
builder currently has to rediscover this. **Ask:** ship a
config-selectable scripted/stub provider, or bless the local-endpoint
pattern in the testing docs with a minimal example brain.

## 2. Internal calls should be visible, countable, and debuggable

A 5-tool-call turn cost 13 model calls; a full run cost 29 requests,
including the freshness classifier firing twice per turn with identical
input. On a metered provider that is a 2–3× cost multiplier nobody
budgeted for. Worse, when the closure judge fails, the error does not
name the failing stage or the expected shape. **Ask:** expose per-stage
call counts in `stats` (framing / freshness / main / judge), de-dupe
the double freshness call, and make internal-stage failures identify
themselves with the expected schema attached.

## 3. Approval denial deserves its own signal

Denying a gated write currently raises `AgentOutputValidationError`
with the runtime's sentence as `raw_text` and empty stats. "Operator
said no" and "model emitted bad JSON" need different handling in any
serious agent (one is a successful safety outcome, the other is a
defect). **Ask:** a typed `ApprovalDeniedError` or
`run_state="approval_denied"`, with partial stats preserved.

## 4. Typed output should behave identically for subagents

Our main agent's plain-JSON answer validated; the skeptic subagent's
identical style of answer was silently not captured until returned via
the `submit_output` tool call its entry step offers. A tool-less child
routed to `browse_then_answer` by the freshness classifier produces no
output and no warning. **Ask:** one documented capture contract for
`output_type` across main and delegated runs, plus a guardrail (or at
least a diagnostic) when a child without tools is routed browse-first.

## 5. Document what sessions actually replay

Same-`session_id` continuity carried conversation text but not tool
results, so our finalize phase re-fetched everything. Fresh data suited
a market agent, but the behavior was discoverable only by logging
requests. The prompt also reappears JSON-escaped inside a
`CURRENT TASK` envelope, which broke our first evidence parser.
**Ask:** document session replay semantics (messages? tool results?
summaries?) and provide a structured way to hand evidence between
phases of one workflow.

## 6. Small environment papercuts add up

- `NO_PROXY` containing `[::1]` crashes local-endpoint runs with
  `InvalidURL: Invalid port: ':1]'` — sanitize or name the variable in
  the error.
- The `zai` preset defaults to a paid model (`glm-5.2`); free-tier
  builders must know to pass `glm-4.7-flash`. Label paid defaults.
- `cortensor-portal` is documented as non-retrying; a `--timeout`
  guidance note in the preset docs would save failed demo runs.
- Tool results are wrapped (`{"outputs": {"data": …}}`) and capped at
  4,000 chars by default; both facts belong in the `@tool` docs,
  because they shape tool design (summarize inside the tool).

## 7. What worked really well

- **Risk-scoped tools + approval callback** are a clean, honest
  permission model: `READ_ONLY` tools ran freely, the one write
  required an explicit decision, and denial genuinely persisted
  nothing. This is the right default shape for agent safety.
- **Forced first tool** (`forced_tools`) made the workflow's entry
  deterministic without brittle prompt engineering.
- **Pydantic typed output** with instructive validation errors let us
  build a principled fallback: on validation failure we render from
  live tool evidence and label it, instead of crashing or bluffing.
- **`subagent()` delegation** with its own instructions and typed
  output made the skeptic pattern trivial to express once the capture
  contract (item 4) was understood.
- **Programmatic config** (`config init` + patching `agents.json`)
  made provider switching a one-line CLI flag, which is exactly the
  swappable-inference story Cortensor wants to tell.
- **Run stats** (`llm_calls`, `tool_calls`, `tool_errors`,
  `duration_ms`) were accurate and immediately useful for diagnostics
  and for this report.

## 8. Design lessons from our side

- Put determinism in tools, judgment in the model: the classifier is
  plain Python with a published rule table, so the verdict is
  reproducible and the model cannot invent numbers.
- Summarize inside tools: breadth (100 listings → 5 numbers) kept us
  far from the tool-result size budget.
- Treat delegation as a review step, not a second author: the skeptic
  can only challenge evidence, and its failure degrades the briefing
  gracefully (flagged, never hidden).
- Keep long-term memory app-owned (JSONL) and short-term memory in the
  session; each is testable independently.
