# MinionHelp

A docs-grounded support copilot for developers building with the
[OpenMinion](https://www.openminion.com/docs/) Python SDK (0.1.25) and
[Cortensor](https://docs-v2.cortensor.network/). Built for
**Cortensor Hackathon #5** (DoraHacks hackathon 2418).

Ask a setup question, get an answer with citations — and when the question
exposes a real bug or docs gap, MinionHelp drafts a GitHub issue that you
must approve before it counts as accepted. Nothing is ever filed
automatically.

## How it works (SDK workflow)

```
you ──► minionhelp.py ask "how do I configure the Cortensor provider?"
          │
          ├─► search_docs  (local snapshot: 42 OpenMinion + Cortensor pages)
          ├─► fetch_doc    (live re-fetch for exact wording)
          ├─► check_version / check_config (local install + provider setup)
          ├─► Agent(output_type=Answer)  — typed {answer, citations,
          │       confidence, open_questions}, one durable session per user
          ├─► Handoff → citation_checker peer (re-fetches each cited URL,
          │       verifies the quote is really there)
          ├─► draft_issue  (WRITE_SAFE: approval-gated; draft only, never filed)
          ├─► run_stream with live progress; ProviderError / TurnTimeoutError
          │       surfaced, never swallowed
          ├─► one automatic retry in a fresh session when the brain replaces
          │       the answer with its canned task-context clarify
          └─► markdown fallback: when the model returns markdown instead of
              the Answer JSON, the CLI rebuilds a structured answer from the
              reply + the docs the agent actually fetched (citations capped
              at 3, confidence 0.5, fallback declared)

The issue-draft flow is also available one layer down via
`APIRuntime.run_turn` — see `minionhelp/draft.py`
(`minionhelp.py draft-issue --title ... --context ...`).

## Providers and models (verified live 2026-12-04)

Default is Groq `openai/gpt-oss-120b`. OpenRouter
`nvidia/nemotron-3-ultra-550b-a55b:free` is the fallback
(`--provider openrouter`), and SandBase
`deepseek/deepseek-v4.1-flash:free` is the third provider
(`--provider sandbase`, wired via the SDK's `custom-openai-compatible`
preset). All three are free tiers with daily caps, and the brain makes
several LLM calls per turn — on 4 Dec the Groq 120b daily token budget
ran out mid-verification, the OpenRouter free-model daily request
budget ran out too, then qwen hit its daily budget and 20b 413'd on
per-minute tokens, so the remaining checks and the demo video ran on
SandBase. Keep a second (and third) provider wired: the first one will
run dry mid-demo. See [What We Learned](WHAT_WE_LEARNED.md) #10 and #12.

The config the SDK reads (`.openminion/agents.json`) is patched on
every run: the provider comes from the config's default agent entry, not
from `Agent(model=...)`, and the brain has its own 300s turn clock
(`runtime.brain_turn_timeout_seconds`) that MinionHelp raises to the
`--timeout` you pass. See [What We Learned](WHAT_WE_LEARNED.md) #5 and #8.

## Setup

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

No keys in files. On first run MinionHelp fetches a fresh short-lived
vault surrogate for the provider key (Groq by default), or uses a
`*_API_KEY` already present in the environment. The project-local
OpenMinion config (`.openminion/agents.json`, required by the SDK — see
[What We Learned](WHAT_WE_LEARNED.md)) is generated automatically on
first run; all runtime state lives under `.openminion-home/`.

## Usage

```bash
# Ask a question (Groq, model openai/gpt-oss-120b by default)
python minionhelp.py ask "how do I configure the Cortensor provider?"

# Same, as a different user (separate durable session)
python minionhelp.py ask "why does Agent() fail in a fresh folder?" --user toni

# Use OpenRouter instead of Groq
python minionhelp.py --provider openrouter ask "..."

# Show versions + snapshot info (no model call)
python minionhelp.py version

# Re-run the known-issue repro probes (see WHAT_WE_LEARNED.md)
python minionhelp.py probe

# Draft an issue through the lower-level APIRuntime path (draft only)
python minionhelp.py draft-issue --title "Config file not found in fresh folder" \
  --context "Agent() in an empty folder raises ConfigManagerError ..."
```

When the agent drafts an issue, the run pauses and shows you the exact
draft:

```
[approval requested id=...] tool=draft_issue
args: {"title": "...", "body": "..."}
Approve this exact action? [yes/no]
```

Answer `yes` to accept the draft (it is still only a draft — nothing is
filed), anything else to deny it. Piping `yes`/`no` on stdin works too.

## Tests

```bash
pytest tests/ -q   # 36 tests, no model key needed
```

## Docs snapshot

`docs/` holds a build-time snapshot of the OpenMinion docs (30 pages)
and Cortensor docs-v2 (12 pages), fetched 2026-12-04 — see
`docs/index.json`. Re-fetch with:

```bash
python scripts/fetch_docs.py
```

## Repo map

| Path | What it is |
| --- | --- |
| `minionhelp.py` | CLI (`ask` / `version` / `probe` / `draft-issue`) |
| `minionhelp/auth.py` | vault surrogate fetch + httpx proxy fix |
| `minionhelp/docs_store.py` | snapshot search + live fetch |
| `minionhelp/agent.py` | tools, Answer model, agent + checker factory |
| `minionhelp/draft.py` | APIRuntime lower-level draft path |
| `minionhelp/probes.py` | known-issue repro probes |
| `minionhelp/approval.py` | approval decision rule |
| `docs/` | 42-page docs snapshot + manifest |
| `scripts/fetch_docs.py` | snapshot fetcher |
| `tests/` | pytest suite (36 tests, key-free) |
| `BUILDING_BLOCKS_TESTED.md` | what was tested, what worked, what did not |
| `WHAT_WE_LEARNED.md` | findings + actionable product feedback |

## Known limits (verified live — see WHAT_WE_LEARNED.md)

- Typed output is model-dependent: the Pydantic schema is never shown to
  the model (#853), so on long docs turns models return markdown instead
  of JSON. The CLI falls back deterministically (see above) rather than
  failing, and declares it.
- The brain requires a `task_update` sidecar on tool calls and replaces
  the answer with a canned clarify when it is missing — the models never
  emit it. The CLI retries once in a fresh session.
- The citation-checker peer itself fails typed validation on most turns,
  so citations are usually left unverified — the quotes are real page
  text, but the checker cannot confirm them.
- The model can invent config details (filenames, URLs, model names)
  even with the docs in front of it. Treat every config value in an
  answer as a claim to check against the cited page, not as fact.

## License

MIT. MinionHelp is an original build for Cortensor Hackathon #5; it
quotes the OpenMinion and Cortensor docs (links in `docs/index.json`)
for citation purposes only.

## Demo video

79-second demo (Cortensor Hackathon #5): https://youtu.be/fMSz116XXj0
