# BriefForge — a research-brief agent on OpenMinion 0.1

**Cortensor Hackathon #5 entry** — theme: *Build with OpenMinion*.
License: Apache 2.0. Original work, built for this hackathon.

BriefForge turns one topic into a short, sourced research brief. It plans
search angles, reads public pages, saves evidence to persistent memory,
asks a human to approve the finished brief before writing it to disk, and
returns the brief as a typed `ResearchBrief` JSON object.

## What it does

```
topic ──> plan 3-5 search angles ──> search keyless public APIs
      ──> fetch the best pages ──> save evidence notes (memory)
      ──> synthesize, every finding cited ──> human approval
      ──> briefs/<slug>.md  +  ResearchBrief JSON on stdout
```

- **Multi-step workflow:** recall → search → fetch → note → synthesize → approve → publish.
- **Tools:** `search_web`, `fetch_url`, `save_note`, `recall_notes`, `finalize_brief`.
- **Memory:** notes persist in `data/notes.json` across runs; `recall_notes`
  reuses earlier findings instead of re-researching.
- **Human approval:** publishing (`finalize_brief`) always asks the human.
  Routine, reversible `save_note` writes are auto-approved by policy.
- **Typed output:** `ResearchBrief` (Pydantic) — topic, executive summary,
  key findings with per-claim citations, sources, open questions, limitations.
- **Reproducible:** same topic, same tools, same config → same brief shape;
  every claim traces to a fetched URL.

## Quick start

### Environment setup

- Python 3.11+ (developed on 3.12.3).
- A model provider key. Default: Google Gemini (free tier) via `GEMINI_API_KEY`.

```bash
python -m venv .venv
.venv/bin/pip install -e .          # installs openminion + pydantic
export GEMINI_API_KEY="your-key"    # real key: direct endpoint (agents.json)
```

### How to run

```bash
# Interactive: the agent asks before writing the brief.
python run_brief.py "Cortensor decentralized AI inference network"

# Verification mode: auto-approve confirmations (each grant is logged).
python run_brief.py "local-first AI agent frameworks" --approve-all
```

`run_brief.py` prepares the environment (sanitizes `NO_PROXY` for httpx,
scopes OpenMinion state to the project's `.openminion/` dir) and then runs
the CLI. The brief is printed as JSON on stdout; the markdown file lands
in `briefs/`. Exit codes: 0 = brief produced, 1 = run failed,
2 = no brief produced.

### Model and prompts

- **Model:** `gemini-flash-lite-latest` (free tier). Set in `agents.json`
  and overridable with `--model`. The SDK's recommended `gemini-3.6-flash`
  was not used because the free tier was verified with the flash-lite model.
- **Prompts:** the agent instructions live in `briefforge/agent.py`
  (`INSTRUCTIONS`). The key rules: recall first, 3-5 search angles, fetch
  2-4 pages, save evidence as notes, every finding cites a fetched URL,
  no invented facts, and the final message is only the JSON object.

## Agent API

The agent is built on the OpenMinion Python SDK (`openminion.Agent`).

| Agent | Entry | Tools |
| --- | --- | --- |
| `briefforge` | `briefforge.agent.build_agent()` / `python run_brief.py "<topic>"` | `search_web`, `fetch_url`, `save_note`, `recall_notes`, `finalize_brief` |

Public endpoints (CLI surface):

- `python run_brief.py "<topic>" [--approve-all] [--model M] [--config agents.json] [--data-dir data] [--briefs-dir briefs] [--timeout 600]`
- `briefforge.agent.build_agent(config_path, model, session_id)` → `openminion.Agent`
- `briefforge.agent.approval_callback(tool_name, tool_args, approval_id)` → `bool`
- `briefforge.bridge.serve(host, port)` → local OpenAI-compatible server (see below)

### Tools

| Tool | Scope | What it does |
| --- | --- | --- |
| `search_web(query, max_results=5)` | READ_ONLY | Searches keyless public APIs: Wikipedia opensearch, Hacker News Algolia, GitHub repo search, OpenAlex (best-effort). Returns JSON list of `{title, url, snippet, source}`. |
| `fetch_url(url)` | READ_ONLY | Fetches one public HTTPS page (stdlib only, 15s timeout, 200KB cap), returns `{url, title, text}` (~6000 chars). |
| `save_note(title, content, source_url="")` | write, idempotent | Appends an evidence note to `data/notes.json`. |
| `recall_notes(query, limit=5)` | READ_ONLY | Keyword search over saved notes. |
| `finalize_brief(markdown, filename="")` | write, idempotent | Writes the brief to `briefs/<slug>.md`. Human-approval gate. |

## How to test on Cortensor

BriefForge runs **local-first** on the OpenMinion 0.1 SDK; no Cortensor
node, no `$COR`, and no staking are needed to build or run it. To test it
the way the hackathon intends:

1. Install as above and run two topics (see "What was tested").
2. Check the outputs: `briefs/*.md` + the JSON on stdout + `data/notes.json`.
3. Run the test suite: `.venv/bin/python -m pytest tests/ -q` (24 tests).
4. Optional — Portal / Cortensor-hosted inference: the hosted path is
   `https://api.cortensor.app` (OpenAI-compatible `/v1/chat/completions`).
   It does **not** support tool/function calling (tool use must stay
   client-side), and access is capacity-limited, so Portal is not required
   for this entry and was not used. Point `agents.json` at the Portal
   base URL with a `CORTENSOR_API_KEY` to try it; expect tool calls to
   fail server-side and the agent to fall back to plain text.

## What was tested

- **Live bridge test** (`scripts/test_bridge_live.py`): plain completion
  returns `BRIDGE-OK`; a forced `get_weather` tool call round-trips with
  correct name and arguments. Passed.
- **Smoke test** (`scripts/smoke_test.py`): one trivial agent turn through
  the SDK. Used during development; superseded by the full runs.
- **Verification run 1** — topic *"Cortensor decentralized AI inference
  network"*: full workflow (search → fetch → 1 note → approval →
  `briefs/cortensor-decentralized-ai-inference-network.md`), exit 0.
  Typed JSON produced via the serialize fallback (see "What we learned").
- **Verification run 2** — topic *"local-first AI agent frameworks
  persistent memory"*: full workflow (2 notes → approval →
  `briefs/local-first-ai-agent-frameworks-persistent-memory.md`), exit 0,
  10 findings, 5+ fetched GitHub sources.
- **Test suite**: 24 tests, all passing (`pytest tests/ -q`):
  models, note memory, web helpers (local-server fixture + canned API
  payloads), bridge translation (request/response/SSE, no network),
  brief serialization (including the real run-2 brief file), agent tools.

## Demo / usage docs

Example session (verification mode):

```bash
$ python run_brief.py "Cortensor decentralized AI inference network" --approve-all
[briefforge] bridge on 127.0.0.1:38105
[approval] auto-granted for finalize_brief (call_...)
{
  "topic": "Cortensor decentralized AI inference network",
  "executive_summary": "Cortensor is a decentralized AI inference network ...",
  "key_findings": [
    {"claim": "Distributed Inference: ...", "citations": ["https://github.com/..."]}
  ],
  "sources": [{"title": "...", "url": "https://github.com/..."}],
  "open_questions": [],
  "limitations": ["Public documentation ... is currently limited ..."]
}
```

The demo video for the DoraHacks submission is a screen recording of this
flow (≤3 minutes). No video file is committed to this repo.

## Building Blocks Tested

What was exercised in OpenMinion 0.1.25, and what happened:

| Building block | Result |
| --- | --- |
| `openminion.Agent` facade + `output_type` (Pydantic) | Works. Typed output is validated; see the JSON-repair note below. |
| `@openminion.tool` decorator (READ_ONLY vs write, `idempotent`) | Works. Read tools run without confirmation; writes route to `approval_callback`. |
| `approval_callback` in `Agent.run` | Works. Receives `(tool_name, tool_args, approval_id)`; return value gates the call. |
| `session_id` / runtime state (`OPENMINION_DATA_ROOT`) | Works. State is scoped per project. |
| Provider config (`agents.json`, `providers.openai` + `base_url` + `api_key_env`) | Works, with a caveat: the runtime provider id must be `openai` (the Gemini setup preset is only a setup-time alias; `providers.gemini` raises `Unknown provider`). |
| Gemini via the OpenAI-compatible endpoint | Works with a **real** key. Fails with a vault-surrogate key (see below) — worked around with the local bridge. |
| Memory (note store via tools) | Works. Notes persist across runs in `data/notes.json`. |
| MCP / A2A / subagents (`Handoff`) | Not used. Single-agent design was enough; adding them would not have improved reliability. |
| Portal / Gemma4 | Not tested — access is capacity-limited and Portal does not support tool calling, which this agent needs. |

## What We Learned

1. **The typed-output repair loop matters.** `gemini-flash-lite-latest`
   reliably does the research, tools, and approval steps, but answers its
   final turn in markdown instead of the bare JSON object — twice, even
   after a short repair turn. The CLI therefore falls back to
   `briefforge.serialize.brief_markdown_to_model`, which parses the
   finalized markdown into the typed `ResearchBrief` (dropping any
   finding without a citation rather than faking one). The research and
   citations are the agent's own finalized work; only the representation
   changes. This is documented, tested, and logged on stderr.
2. **Vault-surrogate keys only swap on the native API.** A `hsurr:`
   surrogate is swapped for the real key only when sent as the
   `x-goog-api-key` header to `generativelanguage.googleapis.com`. The
   OpenAI-compatible endpoint needs `Authorization: Bearer`, which is not
   swapped, so direct calls fail with "Please pass a valid API key".
   `briefforge/bridge.py` is a localhost-only OpenAI→Gemini translator
   that fixes this in this environment; with a real key the direct
   endpoint in `agents.json` is used. `run_brief.py` picks automatically.
3. **httpx 0.29 breaks on bracketed IPv6 `NO_PROXY` entries** (`[::1]`,
   `[fd8b:...]`) with `InvalidURL: Invalid port`. The launcher strips
   bracketed entries in-process only.
4. **Search engines block this egress IP** (DuckDuckGo "anomaly" page,
   Brave captcha). The agent instead uses keyless documented JSON APIs
   (Wikipedia, HN Algolia, GitHub, OpenAlex) — more reproducible than
   scraping, and no keys to manage.
5. **Config gotcha:** `providers.gemini` is not a runtime provider id;
   the Gemini preset maps to the `openai` adapter with the Gemini
   OpenAI-compatible base URL. Using `providers.openai` with that base
   URL is the correct config.
6. **A simple agent that works reliably wins over a fancy one.** The
   single-purpose design (one workflow, five tools, one approval gate)
   survived every failure mode above; each fix is small and testable.

## Limitations

- The small flash model sometimes answers the final turn in markdown;
  the typed JSON then comes from the serialize fallback (logged).
- Search coverage depends on the four keyless APIs; paywalled or
  JS-heavy pages cannot be fetched, and `fetch_url` caps text at ~6000
  chars per page.
- The local bridge (`briefforge/bridge.py`) is environment-specific
  (vault-surrogate keys); it is not needed with a real API key.
- No MCP/A2A/multi-agent features are demonstrated; the entry is
  deliberately single-agent.
- The Hackathon #5 submission repository URL (for the required PR) was
  not published at the time of writing, and payout/wallet instructions
  are still TBD on the hackathon page — both are tracked as open items,
  not blockers for the build.

## Future improvements

- Add a second agent (verifier) via `Handoff` that re-checks each
  citation against its fetched page before finalization.
- Add scheduled runs (daily brief on a fixed topic list) using the
  runtime's scheduling building blocks.
- Add an MCP client tool so the agent can query external MCP servers.
- Try the Cortensor Portal path once access is available, and report
  latency/reliability findings.
- Support more models via the same provider config (Anthropic, Ollama).

## Project layout

```
agents.json            default OpenMinion config (direct Gemini endpoint)
run_brief.py           launcher: env prep, optional bridge, CLI
briefforge/
  __init__.py          public API (models)
  agent.py             tools, approval policy, Agent factory, instructions
  bridge.py            localhost OpenAI -> Gemini bridge (surrogate keys)
  cli.py               CLI runner + JSON repair + serialize fallback
  memory.py            JSON note store (persistent memory)
  models.py            ResearchBrief / Finding / SourceRef (Pydantic)
  serialize.py         markdown brief -> typed ResearchBrief
  webtools.py          keyless search + page fetch (stdlib only)
tests/                 24 tests (pytest)
scripts/
  smoke_test.py        one trivial agent turn through the SDK
  test_bridge_live.py  live bridge test (plain + forced tool call)
  debug_run.py         debug harness printing the raw model reply
briefs/                finalized briefs (generated)
data/                  notes.json memory store (generated)
```

Reference clones `_openminion/` and `_examples/` were used during
development to study the SDK and are not part of the submission
(see `.gitignore`).
