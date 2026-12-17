# Promise Ledger

Promise Ledger is a grounded commitment tracker and conflict-detection agent built on OpenMinion 0.1 (`openminion==0.1.27`). It turns weekly engineering meeting notes into an append-only SQLite event ledger, flags due-date conflicts and silent commitments with verbatim source quotes, and uses three-layer attribution to separate OpenMinion memory-store bugs from retrieval gaps and model errors.

> Privacy note: the included corpus (`examples/corpus/week-01.md`..`week-04.md`) is synthetic and uses role handles only (`release-lead`, `backend-lead`, `docs-lead`, `infra-lead`, `qa-lead`). Do not run live cloud presets on confidential meeting notes containing personal or client information.

## Demo Video

- **Public 1080p Walkthrough (`3:54`):** https://youtu.be/n1dNXR4Iph8
  - `0:00`: Commitment Register (`4 flagged · 4 open · 1 closed`), SHA-256 hash chain, and character-span note traceability
  - `1:03`: Grounding Gate sandbox (zero DB writes): quote contradiction (`due_contradicts_quote`) and `v2.4` version bait rejection (`due_unverified`)
  - `1:51`: Live `gemini-3.5-flash-lite` `ApprovalBroker` `write_nudge` gate (`Deny 0 bytes` -> `Approve` atomic `outbox/c-01.md`) and sanitized `Ask ledger` Q&A
  - `2:44`: Dark Mode Memory Diagnostics: real SQLite FK `IntegrityError` absorbed -> rebuilt `4 active = 4 open`, 3-layer attribution, and filed issues `#1208`-`#1211`
  - `3:28`: Verification summary (`48 passed, 4 strict xfailed`, `ruff 0`, CI `4/4` green across Ubuntu & Windows, `cortensor/community-projects#225`)

## Judging Criteria Evidence

| Official Criterion (Weight) | How Promise Ledger Demonstrates It | Verifiable Proof |
|---|---|---|
| Working functionality & useful outcome (25%) | Tracks multi-week release commitments, isolates ungrounded dates/quotes, generates exact `--as-of` drift boards, and gates outgoing nudges | `python -m promise_ledger demo --as-of 2026-12-16` & [`examples/runs/gemini/run.md`](examples/runs/gemini/run.md) |
| Building-block findings & feedback (25%) | Documents 4 reproducible upstream bugs/findings (`#1208`-`#1211`) + `#1148` deadline note with minimal repros and verified fix patches | [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md), [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md), [`docs/findings/`](docs/findings/) |
| Meaningful OpenMinion SDK usage (20%) | Uses `Agent(output_type=...)`, `@tool` scoping + `approval_callback`, `APIRuntime.submit_turn` streaming, `MemoryService` handover, and `AgentRunResult.metadata` telemetry | [`src/promise_ledger/runtime.py`](src/promise_ledger/runtime.py), [`memory_mirror.py`](src/promise_ledger/memory_mirror.py), [`attribution.py`](src/promise_ledger/attribution.py) |
| Reproducibility & demo quality (20%) | Offline quickstart with zero API keys, `48 passed, 4 strict xfailed`, CI `4/4` green (`ubuntu-latest` / `windows-latest`), 3-view Web UI (`promise-ledger ui`), and `1080p` demo video | [`tests/`](tests/), [`.github/workflows/ci.yml`](.github/workflows/ci.yml), https://youtu.be/n1dNXR4Iph8 |
| Relevance to Cortensor builder workflows (10%) | Isolates Cortensor Portal vs OpenAI config scope, exposes Router retry/pending pitfalls, and separates store/context/model drift cleanly | [`presets.py`](src/promise_ledger/presets.py), [`attribution.py`](src/promise_ledger/attribution.py), [`docs/architecture.md`](docs/architecture.md) |
| Bonus: Bug Reports & Verified Fix Patches | Upstream issues `#1208`-`#1211` filed + triaged with isolated repros; verified 2-pass FK & pending-check patches ready under [`docs/findings/patches/`](docs/findings/patches/) | [`docs/findings/patches/`](docs/findings/patches/) (no unsolicited upstream PRs) |

## Problem

Multi-week release syncs fail quietly when one person moves a deadline in week 3 and another team still plans against the week-2 date in week 4. Storing raw notes in an agent's memory without deterministic grounding creates two failure modes:

1. Unverified text or prompt-injected instructions can pollute the state store.
2. When an agent reports the wrong due date, builders cannot tell whether the memory store failed to supersede the old record, retrieval omitted it from context, or the model ignored the context.

Promise Ledger enforces a single architectural rule: **the SQLite event ledger is the source of truth; OpenMinion memory is a rebuildable projection.**

## Offline Quickstart (No API Key Required)

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

# 1. Run deterministic offline demo on the 4-week synthetic corpus
python -m promise_ledger demo --as-of 2026-12-16

# 2. Run the full offline test suite (unit + fake-OpenAI + fake-Router + real OpenMinion MemoryService)
pytest -q
```

Expected output from `promise-ledger demo --as-of 2026-12-16`:
- `[CONFLICT] c-01` (`Freeze v2.4 API schema`): ledger due `2026-12-18` (2026-W50) vs stale restatement `2026-12-11` (2026-W51), backed by both verbatim quotes.
- `[OVERDUE] c-03` (`Publish migration checklist`): due `2026-12-11` (`5d` past `2026-12-16`).
- `[MOVED] c-05` (`Ship webhook retry guard`): moved `1x` (`2026-12-18 -> 2026-12-21`).
- `[SILENT] c-02` (`Provision staging TLS rotation`): not mentioned in the last 2 notes (`last seen 2026-W48`).

## Architecture

```text
Weekly Notes (Markdown + YAML)
  --> extract.py: Agent(output_type=Changeset), memory_enabled=false
  --> grounding.py + reconcile.py: verbatim span & date gate (accept / reject / needs_human)
  --> store.py: append-only SQLite ledger (BEGIN IMMEDIATE + SHA-256 hash chain)
  |--> board.py: deterministic --as-of flags (CONFLICT, OVERDUE, MOVED, SILENT)
  |--> nudge.py: @tool(dangerous=True) write_nudge + ApprovalBroker -> outbox/<cid>.md
  |--> memory_mirror.py: OpenMinion MemoryService projection + FK crash rebuild (4 == 4)
  +--> attribution.py: AgentRunResult.metadata audit (L1 Ledger vs L2 Store vs L3a Context vs L3b Model)
```

See [`docs/architecture.md`](docs/architecture.md) for full module boundaries.

## Web UI (Optional Visual Workspace)

Launch the zero-dependency workspace backed by the SQLite ledger and OpenMinion `0.1.27` runtime (zero Node/npm setup required; works offline and with live `GEMINI_API_KEY`):

```bash
python -m promise_ledger ui
# Or with portless:
portless promise-ledger python -m promise_ledger ui --no-open
```

The UI is structured around three operational views:

- **Register (`1`):** Master-detail commitment table sorted by risk (`CONFLICT`, `OVERDUE`, `MOVED`, `SILENT`, closed), per-commitment due-history diff and weekly timeline (`NEW` / `MOVE` / `RESTATE`), source note inspector with character-span highlighting and on-disk SHA-256 verification badges, a non-blocking single-flight `ApprovalBroker` write gate for `write_nudge` (preview exact bytes and `args_sha256` before writing or denying with `0` bytes), and a sticky streaming `Ask ledger` bar with ungrounded-date detection (`verify_answer_dates`).
- **Grounding Gate (`2`):** Interactive preview inspector with 8 built-in adversarial stress fixtures (quote contradiction, `v2.4` version bait, fabricated quote, dateless remark / injection, closed-commitment move, prior-date move, and subject-reference mismatch) running `check_op_grounding_with_span` and `reconcile_changeset` with zero database writes.
- **Memory Diagnostics (`3`):** Light/Dark theme toggle, `Handover Check` demonstrating the real SQLite FK `IntegrityError` recovery to `4 active == 4 open`, `Attribution Check` (`L1 Ledger` -> `L2 OpenMinion Store` -> `L3a Context` -> `L3b Model`) with an interactive `skip-supersede` fault injector, and upstream OpenMinion issue references (`#1208`-`#1211`).

All HTTP writes enforce loopback-only binding, strict `Host`/`Origin`/`Sec-Fetch-Site`/`X-PL-Token` CSRF checks, lockless WAL reads, single-flight job serialization (`409` when busy), and `Content-Security-Policy` + `nosniff` headers (`0` `innerHTML` calls in static assets).

## Live Run (Free-Tier Provider or Cortensor Portal / Router)

Copy `.env.example` to `.env` (or export one key in your shell):

```bash
# Example with Gemini free tier (OpenAI-compatible endpoint)
export GEMINI_API_KEY="your-key"
python -m promise_ledger ingest examples/corpus --preset gemini --yes
python -m promise_ledger board --as-of 2026-12-16
python -m promise_ledger handover --preset gemini
python -m promise_ledger attribute --preset gemini
python -m promise_ledger nudge c-01 --as-of 2026-12-16 --preset gemini
python -m promise_ledger ask "Which due date is authoritative for c-01?" --preset gemini
```

Supported presets: `gemini` (defaults to `gemini-3.5-flash-lite`; `gemini-2.5-flash` returned HTTP 404 for new AI Studio keys on `2026-12-16`), `groq`, `cerebras`, `openrouter`, `cortensor-portal` (`https://api.cortensor.app/v1`), and `cortensor-router` (`CORTENSOR_ROUTER_URL`; untested against a live Router endpoint, verified offline against `FakeCortensorRouter`).

### Live Run Evidence

A complete verified end-to-end live run against `gemini` (`gemini-3.5-flash-lite`) is recorded under [`examples/runs/gemini/`](examples/runs/gemini/run.md):
- **Ingest (`4/4` notes, `4 open / 1 closed` exact golden parity):** `accept=4/3/1/2`, `reject=0`; `c-04` closed cleanly via `done`, and `2026-W50`'s non-scheduled `"docs-lead will re-link it after sync"` remark was withheld under `needs_human:new_without_due`.
- **Board (`--as-of 2026-12-16`):** `4` open / `4` flagged matching the golden baseline (`[CONFLICT] c-01`, `[OVERDUE] c-03`, `[MOVED] c-05`, `[SILENT] c-02`) backed by verbatim quotes ([`board.md`](examples/runs/gemini/board.md)).
- **Handover:** caught upstream SQLite `IntegrityError: FOREIGN KEY constraint failed` (`9` exported records) and rebuilt `4` active records cleanly matching `open_count=4` with closure tombstones retiring `c-04` ([`handover.json`](examples/runs/gemini/handover.json)).
- **Attribution:** `4/4` open commitments scored `consistent` with `Context Records = 1` and `Truncated = false` ([`attribution.md`](examples/runs/gemini/attribution.md)); `attribute --inject skip-supersede` demonstrates live `store_divergent` fault isolation.
- **Nudge & Ask:** deny left `0` files in `outbox/`; `--allow` atomically wrote [`nudge_c-01.md`](examples/runs/gemini/nudge_c-01.md); `ask` parsed Brain reply envelopes into grounded prose citing `2026-12-18` vs restated `2026-12-11` with `0` unverified dates.

## How It Uses OpenMinion 0.1

| Workflow | OpenMinion Building Block | Isolation & Guardrails |
|---|---|---|
| `ingest` | `Agent(output_type=Changeset)` + `@tool(min_scope="READ_ONLY", idempotent=True)` `open_commitments` and `note_text` | Extraction runs with `memory_enabled: false`; `dates.py` + `spans.py` + `grounding.py` enforce quote spans and due-date consistency; server allocates sequential `c-NN` IDs inside `BEGIN IMMEDIATE` + SHA-256 event hash chain (`verify_chain`) |
| `nudge` | `@tool(dangerous=True)` `write_nudge` + `approval_callback(tool_name, args, approval_id) -> bool` | Writes atomically strictly under `outbox/<commitment_id>.md` on open commitments only; single-flight `ApprovalBroker` binds preview SHA-256 & `args_sha256` with 120s TTL; single deny is final (`0` bytes) |
| `ask` | `APIRuntime.submit_turn` streaming `TurnChunk` (`status` / `approval` / `final_text`) + `handle.resolve_approval` | `envelope.py` normalizes Brain reply wrappers without `eval()`; `verify_answer_dates` flags ungrounded dates; sanitized status events only; explicit `session_id` + `timeout_seconds` |
| `handover` | Internal `MemoryService` (`write_record`, `supersede_by_contradiction`, `export_bundle_snapshot`, `import_bundle_snapshot`) | Isolated in `src/promise_ledger/memory_mirror.py`, pinned to `openminion==0.1.27`; idempotent `{cid}:{event_id}` upserts + `done`/`drop` closures (`4 active == 4 open`); catches SQLite FK `IntegrityError` and rebuilds from ledger |
| `attribute` | Recall runtime `Agent(output_type=RecallAnswer)` + `AgentRunResult.metadata` (`memory_context_record_count`, `memory_envelope_truncated`) | Classifies every open commitment as `consistent`, `store_divergent`, `context_missing`, or `model_divergent` |
| `presets` | Per-preset `agents.json` under `.pl-data/<preset>/` | Writes overrides strictly in `model_connections[].provider_config_overrides` so global `providers.openai` is never overwritten |

## Upstream Findings & Verified Fix Patches

All four novel upstream bugs discovered while building Promise Ledger are reproduced against both `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d`, documented under `docs/findings/`, and encoded as strict `xfail(strict=True)` regression tests in `tests/` (plus a 5th diagnostic note for `#1148`):

1. **[SQLite bundle import FK crash on superseded records](docs/findings/memory-sqlite-bundle-import-fk.md)** ([`openminion/openminion#1208`](https://github.com/openminion/openminion/issues/1208)): verified two-pass fix patch in [`docs/findings/patches/0001-memory-import-two-pass-supersession-links.patch`](docs/findings/patches/0001-memory-import-two-pass-supersession-links.patch).
2. **[`setup --provider cortensor-portal` overwrites global `providers.openai`](docs/findings/setup-cortensor-portal-overwrites-providers-openai.md)** ([`openminion/openminion#1209`](https://github.com/openminion/openminion/issues/1209)): silently redirects sibling `openai` agents using `model_connections` to Portal.
3. **[`CortensorProvider._looks_like_offchain_result_pending` scans valid assistant text](docs/findings/cortensor-pending-detection-scans-answer-text.md)** ([`openminion/openminion#1210`](https://github.com/openminion/openminion/issues/1210)): verified fix patch in [`docs/findings/patches/0002-cortensor-pending-check-skip-answer-text.patch`](docs/findings/patches/0002-cortensor-pending-check-skip-answer-text.patch).
4. **[`CortensorProvider._post_with_retries` unconditionally re-POSTs on pending/timeout](docs/findings/cortensor-resubmits-completion-while-pending.md)** ([`openminion/openminion#1211`](https://github.com/openminion/openminion/issues/1211)): retries full completion payloads on `TIMEOUT` and pending status without an opt-in gate (see `#888`).
5. **[SDK turn deadline defaults to 90.00s under Portal preset (comment on `#1148`)](https://github.com/openminion/openminion/issues/1148#issuecomment-7768663096)** ([note](docs/findings/sdk-turn-deadline-90s-under-portal-preset.md)): distinct from the 45s gateway timeout.

See [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md), [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md), and [`docs/architecture.md`](docs/architecture.md) for full details.

## License

MIT. See [`LICENSE`](LICENSE).
