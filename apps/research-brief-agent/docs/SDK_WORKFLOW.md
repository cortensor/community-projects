# OpenMinion SDK workflow — Research Brief Agent

Everything goes through the SDK's **public facade** —
`from openminion import Agent, tool, ProviderError, TurnTimeoutError,
AgentOutputValidationError`. No deep imports (`openminion.modules.*` are
outside the 0.1.x compatibility policy).

## The workflow

```
question
  │
  ▼
Stage 1 — Agent (tools, free text)
  brief_search ──► SEARCHES registry (what was searched)
  brief_fetch  ──► FETCHED registry (url → extracted text)
  draft answer based only on fetched text
  │
  ▼
Stage 2 — Agent (output_type=ResearchBrief, no tools)
  typed synthesis into question / summary / findings / limitations
  │
  ▼
Local verifier (deterministic Python, no model)
  citation ∈ FETCHED?  claim↔page token overlap ≥ 0.35?
  → SUPPORTED / PARTIAL / WEAK_OVERLAP / SOURCE_NOT_FETCHED
  │
  ▼
output/brief.md + output/brief.json + stdout
```

## SDK pieces used, and how

- **Agent execution** — two composed `Agent` runs (research → synthesis) in
  one repeatable workflow, each with its own instructions and explicit
  `session_id`, so every run is inspectable and reproducible.
- **Decorated tools with permission metadata** — plain Python functions with
  `@tool(min_scope="READ_ONLY", idempotent=True)`, passed via
  `tools=[...]`. `brief_search` is in `forced_tools`, so every run
  demonstrably exercises the tool path instead of answering from memory.
  Tool names are project-prefixed on purpose: generic names such as
  `web_search` normalize onto the runtime's built-in tool IDs and become
  unreachable (Finding 3 in WHAT_WE_LEARNED.md).
- **Provider configuration** — `.openminion/agents.json` declares one agent
  profile (`researcher`). Gemini is represented the way the SDK's own
  `setup` writes it: an `openai`-kind connection whose `base_url` is
  Google's OpenAI-compatible endpoint, with a `provider_identity` block and
  `api_key_env` naming `GEMINI_API_KEY`. No secret is stored in the
  repository. The config also sets
  `runtime.tool_selection.schema_exposure` to `"full"`; the `stub_first`
  default breaks small SDK apps, including the repo's own `tool_agent.py`
  example (Finding 2).
- **Typed output** — `output_type=ResearchBrief` on the bounded, tool-free
  synthesis turn, with a `mode="before"` Pydantic validator coercing a
  string `limitations` into a list (validation is all-or-nothing;
  Finding 5).
- **Error surfaces** — `ProviderError` and `TurnTimeoutError` are caught per
  stage and reported visibly; `AgentOutputValidationError` prints the
  preserved raw model text. Nothing fails silently.
- **Diagnostics** — `openminion doctor --check-turn` passes on this
  configuration (24 ok / 3 warn / 0 fail), including a real turn smoke test
  against the configured model.

The source registry is the key design decision: because the tools record
what they *actually did*, the verification section is evidence-based instead
of model-asserted.
