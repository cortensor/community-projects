# BriefAgent — a research-brief agent on the OpenMinion SDK

BriefAgent turns a topic into a structured, source-cited Markdown research
brief. It is built on the **OpenMinion SDK 0.1.24** (Python) and runs against
**real inference** — no mocks. It was built for
[Cortensor Hackathon #5](https://docs-v2.cortensor.network/ecosystem/hackathon-5/)
(DoraHacks ID 2418).

```text
topic ──► search_web (exactly once) ──► fetch_url (2–3 sources)
      ──► structured brief ──► save_brief (approval-gated) ──► briefs/*.md
```

## Quickstart

```bash
git clone https://github.com/metawo14/cortensor-brief-agent.git
cd cortensor-brief-agent
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# Pick ONE free inference lane (no card, no payment):
export HCNSEC_API_KEY="..."        # hcnsec gateway (DeepSeek-V4.1-Flash)
# or
export SEEK_API_KEY="..."          # 100milionseek (deepseek-v4.1-flash-free)
# or, for native Cortensor inference once you have a Portal key:
export CORTENSOR_API_KEY="..."     # https://api.cortensor.app

./run.sh "Python programming language history"
# → briefs/python-programming-language-history.md
```

`run.sh` loads keys from `~/.hcnsec/api-key` / `~/.100milionseek/api-key` if
present, never prints them, and raises the SDK token budget so multi-page
research fits in one turn.

## Verified end-to-end

| Check | Result | When |
|---|---|---|
| `pytest tests/` (offline) | 2 passed, 3 skipped | 29 Nov 2026 |
| `BRIEF_AGENT_LIVE=1 pytest tests/` | **5 passed in 25 s** (live search/fetch/save) | 29 Nov 2026 |
| E2E: "Python programming language history" | 1 search → 3 fetches → brief saved, 3,868 bytes; every fact cited with a URL | 29 Nov 2026 21:53 WIB |
| E2E: "Cortensor Hackathon #5" (MiniMax lane) | 1 search → 5 fetches → brief saved; agent honestly reports what it could not verify instead of inventing dates/prizes | 29 Nov 2026 22:15 WIB |

Example outputs: [`examples/python-programming-language-history.md`](examples/python-programming-language-history.md)
(verified accurate — Guido van Rossum, CWI, Feb 1991 0.9.0, 1.0 Jan 1994,
2.0 Oct 2000, 3.0 Dec 2008) and
[`examples/cortensor-hackathon-5.md`](examples/cortensor-hackathon-5.md)
(honest failure mode — see "What we learned").

## Provider switching

One `agents.json`, one command. Switch lanes with `--agent`:

| Agent | Runtime provider | Endpoint | Model | Status |
|---|---|---|---|---|
| `brief` (default) | `openai` | `https://api.hcnsec.cn/v1` | DeepSeek-V4.1-Flash (reasoning) | ✅ live |
| `brief-minimax` | `openai` | `https://api.hcnsec.cn/v1` | MiniMax-M3.1-Flash (non-reasoning) | ✅ live |
| `brief-seek` | `openai` | `https://100milionseek.top/v1` | deepseek-v4.1-flash-free | ✅ live |
| `brief-cortensor` | `openai` | `https://api.cortensor.app/v1` | oss-20b | ⏳ needs a Portal-issued key |

```bash
./run.sh --agent brief-minimax "Cortensor Hackathon #5"
./run.sh --agent brief-seek "Topic here"
./run.sh --agent brief-cortensor "Topic here"   # needs CORTENSOR_API_KEY
```

All three agents use the OpenMinion runtime provider `openai` with
per-agent `provider_config_overrides` (the SDK's setup preset ids such as
`cortensor-portal` are **not** runtime provider ids — see "What we learned").

## Architecture

```text
brief_agent/
├── __main__.py    # CLI: topic, --agent, --config, --session, --timeout
├── agent.py       # instructions, approval callback, run_brief()
└── tools.py       # search_web / fetch_url / save_brief / list_briefs
agents.json        # providers + agents (see table above)
run.sh             # env/key loading, proxy sanitising, token budget
tests/test_tools.py
```

- **Tools.** `search_web` (Bing HTML; DuckDuckGo returns a 202 bot-check
  page, Brave 429s from this network), `fetch_url` (browser UA, gzip-aware),
  `save_brief` (writes `briefs/<slug>.md` with a YAML front-matter header),
  `list_briefs`.
- **Approval.** The approval callback approves **only** `save_brief` and
  only into `briefs/`; every other write is denied.
- **Deterministic guardrails.** `search_web` succeeds at most once per run
  (retry only on ERROR, max 2 attempts); `fetch_url` at most 5 calls; the
  instructions say "Call search_web EXACTLY ONCE" and "Fetch at most 3
  pages". Without these the model searched 8× and fetched 0× in ~4 min.
- **Session hygiene.** Every run gets a fresh timestamped session id
  (`brief-<slug>-<YYYYmmddHHMMSS>`); reusing a session id from a failed run
  reloads its persisted working state with an exhausted token budget.

## Cortensor inference — status (verified 29 Nov 2026)

Native Cortensor inference is **not reachable from this environment**, and
the app is wired to use it the moment a Portal key exists. Evidence:

- Hosted gateway `https://api.cortensor.app/health` = 200 (`status: ok`,
  pools gemma4 / oss-20b / qwen active); `/v1/models` = **401** (needs a
  Portal-issued Bearer key).
- Portal frontend unreachable from this VM: `cortensor.app`,
  `portal.cortensor.app`, `app.cortensor.app` all HTTP 000 (DNS resolves to
  198.18.142.34–36, TCP fails). No free Portal signup could be completed
  here; access is coordinated via the Cortensor Discord.
- Public router `router0-m1.cortensor.app`: ping 200, `trial_routes: true`,
  but **every trial request hangs**: `POST /api/v1/trial/completions` 240 s
  → HTTP 000; with session 112, 150 s → HTTP 000; detached 420 s → HTTP 000;
  `/api/v1/trial/delegate` 120 s → HTTP 000. `/api/v1/sessions`, `/info`,
  `/status`, `/miners` all 401 (router bearer token required). Router
  `about`: tasks processed last 24 h = 0, since start = 0.
- x402 routes return 402 until payment proof — a paid path, out of scope.

The `brief-cortensor` agent preset is ready: one env var
(`CORTENSOR_API_KEY`) switches the same agent, tools, and guardrails onto
`https://api.cortensor.app/v1` with model `oss-20b`.

## What we learned (building blocks tested)

1. **Runtime provider ids are not preset ids.** `agents.json` with provider
   `"custom-openai-compatible"` / `"cortensor-portal"` is rejected at
   runtime: `Unknown provider ...; expected one of 'anthropic', 'cerebras',
   'claude', 'cortensor', 'echo', 'groq', 'ollama', 'openai', 'openrouter'`.
   Custom endpoints must use runtime adapter `"openai"` + overrides
   (`src/openminion/modules/llm/setup_catalog.py`).
2. **Reasoning models stall on freshness-sensitive topics.** With
   DeepSeek-V4.1-Flash (reasoning), the topic "Cortensor Hackathon #5"
   produced **zero tool calls in 10+ min** (two runs) — the turn loops in
   decide/verify until the time budget dies and the freshness verifier
   replaces the answer with a refusal
   (`src/openminion/modules/brain/runtime/verification/policy.py`,
   `verify_freshness_answer`; guard in
   `execution/runtime/closure/evaluator.py::_apply_freshness_guard`). The
   same topic on the non-reasoning **MiniMax-M3.1-Flash** completed
   end-to-end (search → fetches → saved brief). The non-fresh topic
   "Python programming language history" works on the reasoning model.
   Hypothesis: the decide step's structured-output parsing is sensitive to
   reasoning traces when freshness obligations are present.
3. **The freshness gate needs structured + dated evidence.** Tool results
   are plain strings; the verifier wants evidence keys such as
   `retrieved_at` / `observed_at` / `date` in the action outputs
   (`_DATED_EVIDENCE_KEYS`). Any successful tool call satisfies the
   live-data check; the dated check needs the runtime to stamp tool
   results.
4. **Token budget default is too small for research.** Default
   `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` = 100,000 (chars/4 heuristic);
   reasoning traces + fetched pages exhaust it mid-run. We set 400,000 in
   `run.sh` and cut the fetch default from 8,000 → 5,000 chars.
5. **httpx breaks on bracketed IPv6 in NO_PROXY.** The egress proxy env
   contains `[::1]`; httpx parses it as host:port and every request fails
   with `InvalidURL: Invalid port: ':1]'`. `run.sh` strips bracketed
   entries from `NO_PROXY`/`no_proxy` first.
6. **Session ids must be slugified.** A `#` in a session id breaks the
   memory scope (`invalid scope: 'session:brief-cortensor-hackathon-#5'`).
7. **Search backend limits the agent.** Bing HTML is the only working
   search here (DuckDuckGo 202, Brave 429), and it does not surface
   `docs-v2.cortensor.network` for Cortensor queries; `cortensor.com`
   pages are JS-heavy and return no readable text to urllib. The agent's
   correct behaviour in that case is to report the gap, not invent facts —
   which is what the Cortensor brief does.

## Hackathon submission notes

- DoraHacks ID 2418; prize pool $1,150 (1st $500, 2nd $300, 3rd $200,
  4th $100, 5th $50), paid in $COR (50% liquid + 50% one-month staking
  lock). Official docs say kickoff/deadline TBD — re-confirm dates at
  submit time. Submission = PR to the dedicated Hackathon #5 repo (URL TBD
  at kickoff) + public repo/README + 1–5 min demo video + "Building Blocks
  Tested" + "What We Learned" notes.
- Judging: working functionality 25%, meaningful OpenMinion SDK use 20%,
  reproducibility/demo 20%, building-block findings & feedback 25%,
  relevance 10%. The Portal is **optional** for qualification.

## License

MIT. No secrets are committed — API keys live only in local `600` files
and are loaded by `run.sh` at runtime.
