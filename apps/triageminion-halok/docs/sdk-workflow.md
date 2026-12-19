# TriageMinion — OpenMinion SDK workflow

How TriageMinion uses the OpenMinion 0.1 Python SDK (0.1.9), block by
block. Only blocks genuinely exercised by the shipped code are claimed;
deliberate non-uses are listed at the end with their measured reasons.

## The workflow in one pass

```text
data/inbox/*.json
  │  load + Pydantic-validate (IssueRecord)          [local]
  ├─ malformed ─────────────────► data/quarantine/*.error.json
  └─ valid
       │  duplicate candidates from durable memory  [local]
       │  one Agent.run, fresh session, text reply  [SDK: agent execution + sessions]
       │  extract JSON + Pydantic-validate locally  [local — see "Structured output"]
       ├─ classification failed ─► data/quarantine/*.error.json
       └─ TriageProposal ────────► data/pending/
             ├─ `approve` (explicit human command) ─► data/outbox/ + memory
             └─ `reject`  (explicit human command) ─► data/outbox/ + memory
  scheduled re-scan: stages only new/changed work; can never approve
```

## Agent execution

- Provider profile is configuration, not code: `openminion setup
  --provider ollama --model <model> --no-chat` writes `agents.json` into
  a project-local `OPENMINION_HOME`; application code constructs
  `Agent(agent_id=None, config_path=None, instructions=…, session_id=…)`
  and never names a vendor.
- **One `Agent.run` per issue**, with `timeout_seconds=900` passed per
  run. The per-run timeout matters: the provider default (60 s) and the
  runtime's nested turn clocks abort slow local turns independently
  (findings K3/K4).
- The classifier is `src/triageminion/classifier.py`
  (`OpenMinionClassifier`); the workflow (`workflow.py`) depends only on
  a two-method protocol, which is what makes the deterministic test
  double and the unit suite possible.

## Sessions

- A **fresh session per issue and per attempt**
  (`triageminion-<issue>-a<attempt>-<nonce>`). Sessions are used for
  *isolation and reproducibility*, deliberately not for continuity:
  accumulated context inflates the composed prompt (~3.7k tokens
  observed), and on CPU inference at ~15 tok/s of prompt processing,
  every extra token is paid for in minutes (Phase 1 measurements,
  `logs/phase1-real-model.md`).
- Consequence: conversational state lives in the project's durable
  memory (below), not in session history.

## Structured output — local, on purpose

- TriageMinion does **not** use `Agent(output_type=…)`. Measured on the
  Ollama preset, the runtime's multi-phase turn returns conversational
  prose instead of the schema, and the SDK raises
  `AgentOutputValidationError` after minutes of compute (finding K2;
  repro: `examples/real_model_check.py`; the same model answers the
  same schema correctly at the raw Ollama API level).
- Instead the model is treated as a text engine: the prompt asks for
  exactly one JSON object; `src/triageminion/parse.py` extracts the
  object (string-aware balanced-brace scan; tolerates fences and prose
  wrappers) and validates it against the `TriageDecision` Pydantic
  schema. A parse/validation failure triggers at most one repair retry
  that shows the model its error; persistent failure quarantines the
  issue instead of crashing the scan.

## Memory

- Durable memory is an inspectable local JSON store
  (`data/memory/triage_memory.json`) of *finalized* decisions:
  normalized content fingerprint (SHA-256) + token set per issue.
  Duplicate detection is exact-fingerprint match, else token Jaccard
  similarity ≥ 0.58 (`src/triageminion/memory.py`). Memory is written
  only by the approval gate — a staged proposal never pollutes it.
- The store exports through the SDK's public `MemoryBundle` type
  (`export-memory` command) so the state is portable in the SDK's own
  interchange shape. Caveat recorded as finding K1: the bundle's
  companion helpers (`save_bundle`/`load_bundle`/…) are not exported at
  top level, so the export writes `MemoryBundle(...).to_json()`
  manually.

## Permissions / approval pattern

- Posture: **the model proposes; a human disposes.** Classifier output
  lands in `data/pending/` and reaches `data/outbox/` only via an
  explicit `approve`/`reject` command (or an explicit `--approve-all` /
  `--approve` / `--reject` flag on a scan). This mirrors the SDK config
  posture observed at setup (`Action policy mode=auto,
  default_action=require_confirm`).
- Honest scope note: the gate is enforced by `TriageWorkflow`, not by
  the SDK policy engine; the workflow process itself only ever writes
  local files, and nothing in the project sends anything externally.

## Diagnostics

- `openminion doctor --check-turn` is part of setup verification
  (`scripts/configure_openminion.py` + README). During Phase 1 the
  doctor's turn smoke test is what first surfaced the sandbox-proxy
  provider failure, before any project code ran.

## Deliberate non-uses (with reasons)

| Block | Why not in the product path |
|---|---|
| Tools (`@tool`, forced tools) | Duplicate candidates are deterministic local data; pre-computing them keeps the single model call single-purpose. Tool-calling also has a trust problem to design around: under the echo provider the flagship tool example exits 0 while the forced tool never fires (finding F2). |
| Delegation / subagents | Each provider call costs ~2–6 min on the reference hardware (measured). A checker-subagent design (recon concept B) multiplies calls per issue and is strictly worse under the latency budget; it also cannot fix the model-run gate. |
| SDK task store / skills | The re-scan is a scheduler-agnostic entry point (`examples/scheduled_rescan.py`) meant to be invoked by cron, a systemd timer, or an OpenMinion task; the SDK's internal task runtime is not exercised by the shipped workflow, and we do not claim it. |
| Cortensor Portal provider | Access is team-issued via Discord coordination (still "TBD" on the hackathon page) and documented as slow/unstable with no retries. The zero-cost local route was verified end-to-end instead; Portal remains an optional second run, not a dependency. |
