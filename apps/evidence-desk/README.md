# EvidenceDesk

A claim-verification agent for evidence-mining work, built on the
**OpenMinion 0.1 Python SDK** (`openminion==0.1.26`) for Cortensor
Hackathon #5.

**Demo video (1:58, English narration):**
[`docs/demo/evidence-desk-demo.mp4`](docs/demo/evidence-desk-demo.mp4) —
real runs: 21 tests, zero-key demo, and a live-model run against the
Cortensor Hackathon #5 docs page ($500 supported / $5,000 unsupported).

EvidenceDesk answers one question reliably: *does this source actually support
this claim — exactly, with quotes I can check, fresh enough, and not a
duplicate of something I already submitted?* That is the workflow behind
prediction-market evidence competitions, where a near-duplicate or a
figure that does not match the source earns nothing.

## What it does

Given a claim and one or more source documents (local files or URLs):

1. **Deterministic grounding** — exact supporting quotes with character
   offsets, figure consistency (every number in the claim must appear in a
   source), and freshness (newest source date vs a configurable window,
   future "scheduled event" dates ignored).
2. **Duplicate memory** — every verified claim is stored in SQLite; a repeat
   or near-duplicate claim in a later run is flagged *before* any model
   spend.
3. **Model synthesis, two turns, same session** — a *gatherer* OpenMinion
   `Agent` whose prompt contains only the claim and the source list (no
   source text) must call the read-only `extract_quotes` / `check_figures`
   tools to see evidence; then a *verdict* `Agent` returns a structured
   verdict via a Pydantic `output_type` (`supported` / `unsupported` /
   `duplicate` / `stale`, confidence, quotes, checks, reasoning) over the
   retrieved quotes. In our captured real-model run the gatherer recorded
   `tool_calls: 2` on both claims. The turns are split because combining
   tool calls and `output_type` in one turn made the model reply in
   markdown / wrong-shape JSON, and `forced_tools` is deliberately not
   used (see `BUILDING_BLOCKS_TESTED.md` finding 3). Cited quotes are
   re-verified at their offsets; unverifiable quotes are dropped and
   confidence is cut. Deterministic figure/freshness/duplicate checks
   stay authoritative app-side.
4. **Independent review** — a bounded OpenMinion `subagent` reviewer
   re-checks the verdict against the quotes and returns a typed opinion.
5. **Human-approved packet** — writing the final submission packet is a
   `WRITE_SAFE` tool call gated by approval. Denied approval writes nothing.

Every degradation is labelled: with the echo provider, on provider failure,
or on invalid model JSON, the verdict falls back to the deterministic
grounding draft and the result says so (`mode: deterministic-fallback`).
A model verdict is never faked.

## Quickstart (zero API keys)

Requires Python 3.11+ (the SDK's declared floor; developed and tested on
Python 3.12).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python demo/run_demo.py
```

The demo runs three claims against a synthetic sample release
(`fixtures/`, clearly labelled fictional): one supported, one with a figure
mismatch (18% / $5.1M claimed vs 12% / $4.2M in the source), and a paraphrase
of the first that duplicate memory catches. It writes an approved submission
packet and prints `Demo PASSED`. A captured transcript is in
[`examples/echo-demo-transcript.txt`](examples/echo-demo-transcript.txt).

Real Cortensor page (not a fixture) — verifies $500 vs $5,000 first-place
prize claims against the live Hackathon #5 docs page fetched by URL:

```bash
python demo/run_cortensor_demo.py
```

Single claim via CLI:

```bash
python -m evidence_desk verify \
  --claim "Northwind Rail revenue rose 12% to $4.2 million in the third quarter" \
  --source fixtures/northwind-release.md \
  --packet out/packet.md --approve
```

Use `--deny` (the default) to see approval denial write nothing.

Sources can also be URLs — `--source` accepts an `http://`/`https://` URL
repeatably, fetched and (for HTML) text-extracted into the same grounding
pipeline:

```bash
python -m evidence_desk verify \
  --claim "<claim to verify>" \
  --source https://example.com/press-release.html
```

(Replace the claim and URL with a real pair; HTML is text-extracted,
plain-text URLs are read as-is.) A captured real-model run against the
live Cortensor Hackathon #5 page is in
[`examples/cortensor-url-transcript.md`](examples/cortensor-url-transcript.md);
URL fetching is also covered by tests against a local HTTP server
fixture (no external network needed): `tests/test_grounding.py`.

## Real model run

Any OpenAI-compatible endpoint works (OpenAI, OpenRouter, DeepSeek, a local
gateway, Cortensor Portal if you have access). Credentials come from the
environment only; the generated OpenMinion config references the key env var
by name and never stores the secret:

```bash
export EVIDENCE_DESK_BASE_URL="https://api.openai.com/v1"
export EVIDENCE_DESK_MODEL="gpt-4.1-mini"
export EVIDENCE_DESK_API_KEY="..."   # your key, environment only
python demo/run_demo.py
```

On rate-limited free tiers add `--pace-seconds 45`: each OpenMinion turn is
several provider calls (orchestration, tool loop, reflection), so turns need
spacing. Our captured real-model run (DeepSeek V4.1 Flash via an
OpenAI-compatible gateway) is in
[`examples/real-model-transcript.md`](examples/real-model-transcript.md)
(gatherer `tool_calls: 2` on both claims), and a real-model run against
the live Cortensor Hackathon #5 page in
[`examples/cortensor-url-transcript.md`](examples/cortensor-url-transcript.md).

## Tests

```bash
pip install pytest
python -m pytest -q
```

21 tests, all zero-key (verified on `openminion==0.1.26`, 14 Dec 2026; originally developed on 0.1.25): quote offsets are exact, figure mismatch detection,
freshness incl. future-date handling, duplicate memory across instances,
typed-output validation, approval denial writes nothing, approval granted
writes the packet, URL source fetching (local HTTP server fixture), the
gatherer prompt containing no source text/quotes (so the model must call
the tools), and the full echo-provider workflow.

## Architecture

```
claim + sources
      │
      ▼
grounding.py ── exact quotes/offsets, figures, freshness   (deterministic)
memory_store.py ── SQLite duplicate check                  (deterministic)
      │  duplicate? ──► verdict "duplicate", no model spend
      ▼
OpenMinion gatherer Agent ── claim + source list only (no source text);
      │             must call @tool READ_ONLY extract_quotes/check_figures
      │             (not forced; see finding 3)
      ▼
OpenMinion verdict Agent ── retrieved quotes + checks,
      │             output_type=EvidenceVerdict (Pydantic), same session
      ▼
quote re-verification at offsets (drop + cut confidence if unverifiable)
      ▼
OpenMinion subagent reviewer ── tools=[], output_type=ReviewerOpinion
      ▼
record claim in duplicate memory
      ▼
optional packet ── @tool WRITE_SAFE write_packet, approval_callback gate
```

| File | Role |
| --- | --- |
| `evidence_desk/grounding.py` | Quotes/offsets, figures, dates, freshness |
| `evidence_desk/memory_store.py` | SQLite cross-session duplicate memory |
| `evidence_desk/models.py` | Pydantic verdict/reviewer contracts |
| `evidence_desk/tools.py` | OpenMinion `@tool` definitions + scopes |
| `evidence_desk/workflow.py` | Pipeline, fallback logic, packet approval |
| `evidence_desk/config.py` | Echo vs OpenAI-compatible provider config |
| `evidence_desk/cli.py` | `python -m evidence_desk verify ...` |
| `demo/run_demo.py` | End-to-end demo (the video script) |
| `demo/run_cortensor_demo.py` | Same workflow vs the live Cortensor docs page (real URL) |
| `issues/` | Ready-to-file GitHub issue drafts for the sharpest SDK findings |
| `repros/` | Minimal repros for every SDK finding we claim |

## OpenMinion SDK workflow used

- `Agent(instructions, tools, output_type, session_id, config_path)` with
  context-manager cleanup; `agent.run(..., timeout_seconds, approval_callback)`.
  Two agents share one `session_id`: a gatherer with read-only tools and
  no typed output, then a verdict agent with `output_type` and no tools.
  `forced_tools` is deliberately not used: on 0.1.25 forcing the
  `WRITE_SAFE` packet tool broke the approval callback entirely, and
  combining tool calls with `output_type` in a single turn made the model
  reply in markdown / wrong-shape JSON (finding 3 in
  `BUILDING_BLOCKS_TESTED.md`).
- `@tool(min_scope="READ_ONLY", idempotent=True)` for grounding tools;
  `@tool(min_scope="WRITE_SAFE")` for the packet writer, gated by
  `approval_callback(tool_name, args, approval_id) -> bool`.
- `subagent(parent, instructions, tools=[], output_type=ReviewerOpinion)` for
  the bounded reviewer.
- Typed output via Pydantic `output_type`; `AgentOutputValidationError`,
  `ProviderError`, and `TurnTimeoutError` handled explicitly.
- Explicit `session_id` per verification; duplicate memory is application
  state (SQLite), deliberately separate from session history.
- `result.stats` surfaced in demo output for diagnostics; `result.metadata`,
  `result.thread_id`, and `result.run_id` are available on every result
  (the repros print the IDs).

See [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md) for what worked,
what broke, and repros, and [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md) for
actionable feedback.

## Why this fits Cortensor

Cortensor's builder stack is about agents doing verifiable work on
decentralised inference. EvidenceDesk is a small, repeatable agent workflow
whose outputs are checkable by construction (exact quotes, offsets, figure
matches) — the kind of agent whose result a validator, a market, or another
agent can audit without trusting the model. It runs unchanged on a hosted
OpenAI-compatible endpoint today and is ready to point at Cortensor
Portal/Router by changing three environment variables
(`EVIDENCE_DESK_BASE_URL`, `EVIDENCE_DESK_MODEL`, `EVIDENCE_DESK_API_KEY`).

## License

MIT — see [`LICENSE`](LICENSE). Ready-to-file GitHub issue drafts for the
three sharpest SDK findings are in [`issues/`](issues/README.md)
(drafts only; not filed yet).
