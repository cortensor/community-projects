# TriageMinion — SDK findings log

Purpose: genuine, reproducible OpenMinion observations for the Hackathon #5
"Building Blocks Tested / What We Learned" notes (25% of the score). Only
real observations are recorded — no speculation dressed up as defects.

## Carried in from recon (2026-10-22)

Full text: `~/workspace/hackathons/cortensor-5/recon/openminion-recon.md` §5.

- **F1** — Dedicated Hackathon #5 submission-repo URL still unpublished six
  days after kickoff, although both official pages say it "will be added
  before kickoff".
- **F2** — The flagship `examples/sdk/tool_agent.py` exits 0 under the echo
  provider while the forced tool never fires: a silent false-positive demo.
- **F4** — First successful `openminion run "hello"` prints an unexplained
  internal `identity.bridge_fallback` WARNING on stderr.
- **F5** — Version drift: openminion.com says "Install v0.1.8"; PyPI/source
  are 0.1.9.
- **F6** — The only credential-free real-model route (Ollama) is documented
  only with an 8B model; no small-model guidance for modest hardware.

## New during build kickoff (2026-10-22)

### K1 — Public `MemoryBundle` class is exported without its companion helpers

- **Repro** (openminion 0.1.9, Python 3.12):

  ```python
  import openminion
  openminion.MemoryBundle            # OK: the class is a public export
  openminion.save_bundle             # AttributeError
  openminion.load_bundle             # AttributeError
  openminion.export_bundle           # AttributeError
  openminion.import_bundle           # AttributeError
  ```

- **Expected**: if `MemoryBundle` is part of the stable top-level API, its
  documented companion helpers (`save_bundle`, `load_bundle`,
  `export_bundle`, `import_bundle` in
  `src/openminion/modules/memory/portability/bundle.py`) are reachable the
  same way, or the docs show the submodule import path next to the class.
- **Actual**: all four helpers raise
  `AttributeError: module 'openminion' has no attribute '...'`. Callers must
  discover the deep submodule path by reading source. Workaround used here:
  `MemoryBundle(...).to_json()` written manually.
- **Impact**: minor API-discoverability rough edge; cost us source-diving
  time while wiring the project's memory export.

### K2 — `Agent(output_type=…)` returns prose, not the schema, on the Ollama preset

- **Repro** (openminion 0.1.9, Ollama 0.40.8, `qwen2.5:3b-instruct`,
  provider timeout raised to 900 s so the calls can complete):
  configure `openminion setup --provider ollama --model
  qwen2.5:3b-instruct`, then run an `Agent` with
  `output_type=TriageDecision` (Pydantic) on one issue
  (`project/examples/real_model_check.py`).
- **Expected**: the Ollama adapter constrains the reply with the schema
  (it sets `format` on the request when a schema is resolved — the same
  mechanism verified working below), and `result.output` is a validated
  `TriageDecision`.
- **Actual**: after 684 s the run raised `AgentOutputValidationError`.
  The canonical body was conversational prose beginning
  `openminion: The issue involves a password reset functionality
  returning a server error (HTTP 500)…` — on-topic analysis, but no JSON
  object anywhere for the SDK's own `_extract_json_object` fallback to
  recover. Full raw text: `project/logs/real-model-check.json`.
- **Control**: the same model, same machine, raw `POST /api/chat` with a
  JSON-schema `format` returned valid JSON
  (`{"decision": "approved", "reason": "…"}`) in 19.5 s
  (`project/logs/ollama-format-test.json`). The model and Ollama's
  schema mechanism are not the failure point; the runtime's multi-phase
  turn hands back a prose "decide" body instead of the schema-formatted
  reply.
- **Impact**: high for anyone building typed-output agents on the only
  credential-free provider: the documented structured-output pattern
  silently degrades into minutes of compute followed by a validation
  exception. Corroboration: the official
  `examples/sdk/structured_output.py` against the same config also
  fails to complete — it exits with an uncaught `TurnTimeoutError`
  after ~3 min of phase retries (see K4).

### K3 — Ollama provider's default 60 s timeout makes the documented local route fail out of the box

- **Repro**: fresh `openminion setup --provider ollama --model
  qwen2.5:3b-instruct --no-chat`; run `openminion doctor --check-turn`
  or any `Agent.run` on a CPU-only machine.
- **Expected**: the only credential-free route works with defaults, or
  setup/doctor warns that the timeout must be raised for local models.
- **Actual**: `OllamaProviderConfig.timeout_seconds` defaults to **60**
  (`src/openminion/base/config/providers.py`; the generated
  `agents.json` carries `60` under both `/providers/ollama` and
  `/system/providers/ollama`). OpenMinion composes ~3,669-token prompts
  (runner-observed); at ~15 tok/s of CPU prompt processing, prompt eval
  alone needs ~4 min, so every `/api/chat` is killed at exactly 60 s
  (Ollama server log: repeated `500 | 1m0s`) and the turn surfaces as a
  provider failure. Raising both config values to 900 made the same
  calls return 200 (durations 2m27s–6m18s). The docs recommend
  `llama3.1` (8B) — slower still — with no timeout guidance.
- **Impact**: high for first-time local builders: the flagship local
  path fails with a generic provider error whose real cause (a config
  default) is three layers away from the message.

### K4 — Several nested turn timeouts (45 s / 90 s / provider) each kill slow local turns independently

- **Observed while running the official
  `examples/sdk/structured_output.py`** against the Ollama config
  above: an inner phase raised
  `TurnTimeoutError: Turn execution timed out after 90.00 seconds`
  (`openminion/services/runtime/ingress/execution.py`), and the
  setup-generated config separately carries
  `gateway.api_turn_timeout_seconds: 45`. Together with K3's provider
  timeout, at least three different clocks (45 s gateway, 90 s ingress,
  60 s provider) can each abort a slow-but-healthy local turn, and no
  single document lists them together or explains which one fired.
- **Impact**: medium — debugging slow local runs becomes a
  whack-a-mole across config layers; error surfaces do not name the
  layer that timed out in one place.

---

## New during the main build (2026-10-23)

### K5 — Every SDK reply text is prefixed with `openminion: `

- **Where:** Python SDK, `Agent.run(...)` result `.text` (Ollama preset,
  both qwen2.5 3B and 1.5B).
- **Repro:** any successful text-mode run, e.g.
  `examples/live_evidence_run.py` (main build, 2026-10-23). All 11
  recorded raw replies across both evidence runs begin with the
  literal prefix `openminion: ` followed by the model's actual output
  (bare JSON or a fenced block). Raw evidence:
  `logs/evidence-qwen2.5-3b-instruct/raw_outputs.jsonl` and
  `logs/evidence-qwen2.5-1.5b-instruct/raw_outputs.jsonl`.
- **Expected:** `result.text` is the model's reply text (the CLI chat
  surface may decorate it with the agent's display name, but the
  programmatic surface should not).
- **Actual:** a presentation-layer prefix (`<agent name>: `) is baked
  into the programmatic text. Any consumer doing strict parsing
  (`json.loads(result.text)`, exact-match checks, downstream piping)
  breaks; TriageMinion's extractor tolerates it only because it scans
  for the first balanced JSON object rather than parsing the reply
  verbatim.
- **Impact:** low severity, high surprise. Worth either removing the
  prefix from the SDK result or documenting it wherever `result.text`
  is introduced.
