# ScoutMinion — a hackathon & bounty scout agent

Built with the **OpenMinion 0.1 Python SDK** for **Cortensor Hackathon #5**.

ScoutMinion watches hackathon/bounty listing pages, extracts the facts that
decide whether an event is worth a solo builder's time, scores them against a
saved criteria profile, and writes a ranked brief. It remembers every listing
it has already reported, so the next run only surfaces what is **new** or
**changed**.

## The workflow

1. **Delegate** — for each source, a coordinator agent spawns one bounded
   extractor subagent (`subagent()` with a 240s timeout).
2. **Fetch (permissioned)** — extractors may call exactly one tool,
   `fetch_listing`, and an approval callback only approves fixture reads and
   an allowlist of hosts (dorahacks.io, devpost.com, hackerearth.com).
3. **Extract (typed)** — extractors return a pydantic `ListingEntry`
   (OpenMinion structured output). A bounded *repair layer* rescues replies
   that fail validation (Markdown fences, agent-name prefixes, type drift)
   without inventing facts.
4. **Anchor (deterministic)** — deadline and prize pool are re-derived from
   the raw page text and used to fill fields the model left empty or that a
   gateway anonymised (see Finding 4). Anchors never overwrite model values.
5. **Score (deterministic)** — plain, unit-tested Python scores each entry
   against the criteria profile (free, online, solo, ≥3 days left;
   live-presentation and traction-judging penalties) with auditable reasons.
6. **Remember** — a persistent seen-store classifies each listing as
   NEW / CHANGED / SEEN across runs.
7. **Report** — a ranked Markdown brief plus a JSON diagnostics block
   (extraction mode per source, retries, anchors applied, failures).

## Setup

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt   # openminion==0.1.24

# Configure any OpenAI-compatible endpoint (key comes from the env var):
export OPENAI_COMPATIBLE_API_KEY=<your key>
.venv/bin/openminion setup --provider custom-openai-compatible \
  --api-format openai-compatible --base-url <https://your-endpoint/v1> \
  --model <model-id> --agent scout --no-focus
```

## Run

```bash
# Demo (bundled listing snapshots, fully reproducible):
./run.sh gnome-tavern.txt aevum-qday.txt cortensor-5.txt terminal3.txt --today 2026-11-30

# Tests (no model calls):
.venv/bin/python -m unittest discover -s tests
```

Outputs land in `out/<run>/brief-<date>.md`; memory persists in
`data/state/seen.json` (gitignored).

> **Environment note:** if your `NO_PROXY` contains bracketed IPv6 entries
> (e.g. `[::1]`), httpx crashes with `Invalid port: ':1]'` before any request
> is sent. `run.sh` sanitises `NO_PROXY` for the agent process (Finding 1).

## Building blocks tested

| Block | How ScoutMinion uses it | Verdict |
|---|---|---|
| Agent execution | Coordinator + extractor runs, CLI entry point | Works |
| Models | Custom OpenAI-compatible endpoint (two gateways tested) | Works, gateway behaviour varies wildly (Findings 4–5) |
| Tools | `@tool fetch_listing` (fixtures + allowlisted fetch) | Works |
| Permissions | `approval_callback` enforcing the fetch allowlist | Works; required for headless runs (Finding 2) |
| Delegation | `subagent()` extractors with typed output + timeout | Works with a fresh parent per source (Finding 3) |
| Structured output | `output_type=ListingEntry` (pydantic) | Fragile with open-weight models (Finding 6) |
| Sessions | Per-extractor session ids; resumable coordinator sessions | Works |
| Memory | Persistent seen-store + criteria profile across runs | Works (app-level, on SDK sessions) |
| Diagnostics | Per-run JSON report incl. failure raw-text dumps | Works; `raw_text` on validation errors is genuinely useful |

## What we learned (findings)

1. **httpx + bracketed IPv6 in `NO_PROXY` = opaque failure.** Every provider
   call failed with `ProviderError: ... Invalid port: ':1]'`. Root cause is
   httpx 0.29 parsing `NO_PROXY` entries like `[::1]`; the wrapped provider
   error hides that completely. *Suggestion:* surface the underlying URL-parse
   error (and the env var involved) in provider diagnostics.
2. **Headless `Agent.run()` silently stalls on the action policy.** With a
   setup-generated config, a first tool call ends the run with a console
   confirmation prompt — or, in an SDK script, a deflection ("I could not
   safely update the task conditions…"). The starter quickstart never mentions
   `approval_callback`. *Suggestion:* raise a typed `ApprovalRequired` error
   in non-interactive contexts instead of ending the turn.
3. **Reusing one parent agent across subagent runs causes deflections.**
   Later `subagent().run()` calls intermittently return the task-conditions
   refusal (raw text is prose, so it surfaces as a validation error). A fresh
   coordinator per source eliminated most of it (run success 1/4 → 4/4).
   *Suggestion:* document the intended parent/session lifecycle for batch
   delegation, or isolate subagent task state by default.
4. **A hosted gateway anonymised entities in the request.** Dates, locations
   and URLs reached the model as `<DATE_TIME>`, `<LOCATION>`, `<URL>` — proven
   gateway-side by calling two different models directly (byte-identical
   placeholders, no SDK involved). Extraction of deadlines silently degraded
   to nulls. *Lesson for builders:* smoke-test any custom endpoint for entity
   fidelity before trusting structured extraction; ScoutMinion's deterministic
   fact anchors exist because of this.
5. **A second gateway was accurate but impractically slow through the SDK**
   (>4 min for one small extraction vs ~30 s on the first gateway), with
   intermittent 503s on one model. Provider choice dominates agent latency;
   per-call timing in diagnostics would help builders see this.
6. **Structured output with an open-weight model failed strict validation on
   most replies** — Markdown fences, an agent-name prefix (`scout: …`),
   boolean `solo_allowed`, prose `format`, `null` for required strings,
   near-miss keys (`title` for `name`). `AgentOutputValidationError.raw_text`
   made a bounded repair layer possible (it rescued the majority of runs).
   *Suggestion:* strip fences/prefixes and coerce obvious type drift in the
   runtime's validator before failing, or add a documented repair hook.

## Demo

- **Video (2:46):** https://www.youtube.com/watch?v=0EsoTfHNlnE — workflow walkthrough, the 15/15 test
  suite, and the recorded real-model runs below.
- **Recorded runs:** `examples/brief-run1-2026-11-30.md` (4/4 listings
  extracted with a real model, ranked with reasons) and
  `examples/brief-run2-2026-11-30.md` (memory cycle: NEW/CHANGED
  classification on the second pass).

## Status

Submission-ready for Cortensor Hackathon #5 (2026-12-19). End-to-end demo
runs green on fixtures (4/4 extracted, brief + diagnostics written; memory
cycle demonstrated) and the unit suite passes 15/15. Extraction quality
still varies run-to-run with a small open-weight model (name/platform
fields occasionally drift, which makes NEW/CHANGED labels noisy) — fuzzy
key matching is the planned next step, along with the live-fetch demo.
