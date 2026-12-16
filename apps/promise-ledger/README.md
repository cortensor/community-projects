# Promise Ledger

Promise Ledger is a grounded commitment tracker and conflict-detection agent built on OpenMinion 0.1 (`openminion==0.1.27`). It turns weekly engineering meeting notes into an append-only SQLite event ledger, flags due-date conflicts and silent commitments with verbatim source quotes, and uses three-layer attribution to separate OpenMinion memory-store bugs from retrieval gaps and model errors.

> Privacy note: the included corpus (`examples/corpus/week-01.md`..`week-04.md`) is synthetic and uses role handles only (`release-lead`, `backend-lead`, `docs-lead`, `infra-lead`, `qa-lead`). Do not run live cloud presets on confidential meeting notes containing personal or client information.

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

## Web UI (Optional Visual Workspace)

Launch the zero-dependency editorial workspace backed directly by the SQLite ledger and OpenMinion `0.1.27` runtime (zero Node/npm setup required; works offline and with live `GEMINI_API_KEY`):

```bash
python -m promise_ledger ui
# Or with portless:
portless promise-ledger python -m promise_ledger ui --no-open
```

The UI exposes three focused views (`Board`, `Handover & Attribution`, and `Corpus & Findings`), Paper/Slate theme switching, side-by-side `CONFLICT` evidence comparison, live `approval_callback` Deny/Approve nudge controls, real FK-crash -> ledger-rebuild handover, and three-layer attribution with an interactive `skip-supersede` fault toggle.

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
- **Ingest (`4/4` first-pass):** `accept=4/3/2/2`, `reject=0`, `needs_human=0` (`calls=2` per note, `~3.0-3.5s` per note).
- **Board (`--as-of 2026-12-16`):** surfaced all four expected flags (`[CONFLICT] c-01`, `[OVERDUE] c-03`, `[MOVED] c-05`, `[SILENT] c-02`) backed by verbatim quotes ([`board.md`](examples/runs/gemini/board.md)).
- **Known limitation (live extraction precision miss):** live extraction also created `c-06` (`due=none`) from the `2026-W50` re-link remark, yielding `5` live open rows vs `4` in the offline golden fixture.
- **Handover:** caught upstream SQLite `IntegrityError: FOREIGN KEY constraint failed` (`9` exported records) and rebuilt `6` active records cleanly from the SQLite ledger ([`handover.json`](examples/runs/gemini/handover.json)).
- **Attribution:** `5/5` commitments scored `consistent` with `Context Records = 1` and `Truncated = false` ([`attribution.md`](examples/runs/gemini/attribution.md)); `attribute --inject skip-supersede` demonstrates live `store_divergent` fault isolation.
- **Nudge & Ask:** deny left `0` files in `outbox/`; `--allow` wrote [`nudge_c-01.md`](examples/runs/gemini/nudge_c-01.md); streaming `ask` returned `[status]` events and cited `2026-12-18` vs restated `2026-12-11`.

## How It Uses OpenMinion 0.1

| Workflow | OpenMinion Building Block | Isolation & Guardrails |
|---|---|---|
| `ingest` | `Agent(output_type=Changeset)` + `@tool(min_scope="READ_ONLY", idempotent=True)` `open_commitments` and `note_text` | Extraction runtime runs with `memory_enabled: false`; explicit `timeout_seconds` (`180s` / `900s`); fresh `session_id` per turn (`pl:<ledger>:<purpose>:<sha12>`) |
| `nudge` | `@tool(dangerous=True)` `write_nudge` + `approval_callback(tool_name, args, approval_id) -> bool` | Writes strictly under `outbox/<commitment_id>.md`; callback denies every tool outside `{"write_nudge"}`; deny leaves 0 bytes |
| `ask` | `APIRuntime.submit_turn` streaming `TurnChunk` (`status` / `approval` / `final_text`) + `handle.resolve_approval` | Always passes explicit `session_id` and `timeout_seconds`; never passes `deliver=False` |
| `handover` | Internal `MemoryService` (`write_record`, `supersede_by_contradiction`, `export_bundle_snapshot`, `import_bundle_snapshot`) | Isolated in `src/promise_ledger/memory_mirror.py`, pinned to `openminion==0.1.27`; catches upstream SQLite FK `IntegrityError` and rebuilds target store from ledger |
| `attribute` | Recall runtime `Agent(output_type=RecallAnswer)` + `AgentRunResult.metadata` (`memory_context_record_count`, `memory_envelope_truncated`) | Classifies every open commitment as `consistent`, `store_divergent`, `context_missing`, or `model_divergent` |
| `presets` | Per-preset `agents.json` under `.pl-data/<preset>/` | Writes overrides strictly in `model_connections[].provider_config_overrides` so global `providers.openai` is never overwritten |

## Upstream Findings & Verified Fix Patches

All four novel upstream bugs discovered while building Promise Ledger are reproduced against both `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d`, documented under `docs/findings/`, and encoded as strict `xfail(strict=True)` regression tests in `tests/` (plus a 5th diagnostic note for `#1148`):

1. **[SQLite bundle import FK crash on superseded records](docs/findings/memory-sqlite-bundle-import-fk.md)** ([`openminion/openminion#1208`](https://github.com/openminion/openminion/issues/1208)) — verified two-pass fix patch in [`docs/findings/patches/0001-memory-import-two-pass-supersession-links.patch`](docs/findings/patches/0001-memory-import-two-pass-supersession-links.patch).
2. **[`setup --provider cortensor-portal` overwrites global `providers.openai`](docs/findings/setup-cortensor-portal-overwrites-providers-openai.md)** ([`openminion/openminion#1209`](https://github.com/openminion/openminion/issues/1209)) — silently redirects sibling `provider="openai"` agents to Portal.
3. **[`CortensorProvider._looks_like_offchain_result_pending` scans valid assistant text](docs/findings/cortensor-pending-detection-scans-answer-text.md)** ([`openminion/openminion#1210`](https://github.com/openminion/openminion/issues/1210)) — verified fix patch in [`docs/findings/patches/0002-cortensor-pending-check-skip-answer-text.patch`](docs/findings/patches/0002-cortensor-pending-check-skip-answer-text.patch).
4. **[`CortensorProvider._post_with_retries` re-POSTs on pending/timeout instead of polling](docs/findings/cortensor-resubmits-completion-while-pending.md)** ([`openminion/openminion#1211`](https://github.com/openminion/openminion/issues/1211)) — amplifies router load during slow responses.
5. **[SDK turn deadline defaults to 90.00s under Portal preset (comment on `#1148`)](https://github.com/openminion/openminion/issues/1148#issuecomment-7768663096)** ([note](docs/findings/sdk-turn-deadline-90s-under-portal-preset.md)) — distinct from the 45s gateway timeout.

See [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md), [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md), and [`docs/architecture.md`](docs/architecture.md) for full details.

## License

MIT — see [`LICENSE`](LICENSE).
