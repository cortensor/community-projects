# Phase 1 — Real-model feasibility log

Date: 2026-10-22. Machine: this VM — 2 vCPU, ~7.7 GiB RAM visible to the
kernel, no GPU, Python 3.12.3, openminion 0.1.9 (recon venv), Ollama 0.40.8.

Question: can OpenMinion complete a **genuine model-backed** run at zero cost
on this hardware? (The echo provider does not count — it calls no model.)

## Route taken

Local Ollama (the only credential-free real-model preset in
`openminion setup --list-providers`; every other preset except echo requires
an API key, and Portal requires a team-issued `CORTENSOR_API_KEY`).

### Ollama install (user-space tarball, no partial-download residue found)

The recon phase had aborted a tarball download at ~1.43 GB; no partial file
remained anywhere under the workspace, `/tmp`, or `~/.cache`, so the download
was redone into `project/downloads/`:

```bash
curl --fail --location -C - -o downloads/ollama-linux-amd64.tar.zst \
  https://ollama.com/download/ollama-linux-amd64.tar.zst
# 1,505,219,659 bytes in 380 s (~4.0 MB/s)
# sha256: 0bb17cc19e9c1339ddbe0cba55148bf068f8f19dec8ec5fd531461aaa207282a
```

The VM had no `zstd` binary (as the recon noted) and `apt-get install zstd`
did not complete in reasonable time, so extraction used the Python
`zstandard` 0.25.0 wheel (installed into `downloads/zstd-pkg/`) streaming
into `tarfile`, extracting to `/usr/local`:

```bash
ollama --version   # client version 0.40.8 (warns until the server is up)
```

### Server

```bash
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_CONTEXT_LENGTH=4096 \
OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_KEEP_ALIVE=10m \
ollama serve        # logs/ollama-serve.log
curl http://127.0.0.1:11434/api/version   # {"version":"0.40.8"}
```

### Model pull

```bash
ollama pull qwen2.5:3b-instruct
# 1.9 GB layer in 732 s (~2.6 MB/s). First pull's blobs landed completely
# but the manifest was never persisted — the server process restarted at
# completion (this sandbox recycles background processes); a re-pull with
# warm blobs finished in 1 s ("writing manifest" / "success").
# Model: Qwen2.5 3.1B, Q4_K_M, native context 32768; runner SIZE 2.2 GB.
```

Ops note: an environment restart later wiped the `/usr/local` install
(system dirs are ephemeral here). Ollama was re-extracted into the
workspace at `project/tools/ollama/` (20 s from the saved tarball); the
model store under `~/.ollama/models` survived. Use the workspace copy.

### OpenMinion configuration (project-local home)

```bash
export OPENMINION_HOME=$PWD/.openminion-home
openminion setup --provider ollama --model qwen2.5:3b-instruct --no-chat
# Configuration saved ... (provider: Ollama); default agent id: "openminion"
```

## Barriers found and fixed (in order)

1. **Sandbox proxy env breaks the provider call.** With this VM's proxy
   variables present, every provider call fails instantly:
   `PROVIDER_ERROR … (InvalidURL: Invalid port: ':1]')` (doctor
   `agent.turn_smoke` FAIL; `agent-check` unhealthy). Stripping only
   `HTTP(S)_PROXY` was **not** enough; the requests reached Ollama only
   after also stripping `ALL_PROXY`/`all_proxy` and `NO_PROXY`/`no_proxy`
   (whose value here contains bracketed IPv6 entries). All OpenMinion
   commands below were run with the full set stripped.
2. **Ollama provider timeout defaults to 60 s.**
   `OllamaProviderConfig.timeout_seconds = 60` (source
   `src/openminion/base/config/providers.py`), and the setup-generated
   `agents.json` carries `60` in both `/providers/ollama` and
   `/system/providers/ollama`. OpenMinion composes ~3,669-token prompts
   (observed in the runner for an `agent-check` turn); at ~15 tok/s of CPU
   prompt processing that is ~4 min before generation even starts, so
   every `/api/chat` died at exactly 60 s (server log: repeated
   `500 | 1m0s`). **Fix applied**: both config values set to `900` in the
   project `agents.json`. After the fix, `/api/chat` returns 200 with
   durations 2m27s / 5m36s / 6m18s / 2m26s.

## Measurements

Direct Ollama (`/api/generate`, cold start, one-sentence triage prompt):

| Metric | Value |
|---|---|
| Model load | 22.2 s |
| Prompt eval | 78 tok @ 12.8 tok/s |
| Generation | 13 tok @ 5.9 tok/s |
| Total | 30.5 s |
| llama-server RSS while loaded | ≈ 2.02 GiB (model SIZE 2.2 GB) |

Runner prompt-processing during OpenMinion calls: ~15.1–15.3 tok/s.
Warm short generation (format test below): ~9 tok/s.

Control experiment (model vs SDK): raw `POST /api/chat` with the same
model and a JSON-schema `format` (the mechanism the Ollama adapter uses)
returned **valid JSON** `{"decision": "approved", "reason": "…"}` in
19.5 s (45 prompt tok, 35 eval tok). The model and the schema mechanism
are fine.

OpenMinion run (`examples/real_model_check.py`,
`Agent(output_type=TriageDecision)`, session `triageminion-live-check`):

- Elapsed **684.2 s** end-to-end for one issue.
- The provider calls completed (200s above) and the model produced a
  substantive, on-topic analysis of the issue — the run is genuinely
  model-backed, not echo.
- **But** the turn's canonical body was conversational prose beginning
  `openminion: The issue involves a password reset functionality…`, with
  no JSON object in it, so the SDK raised `AgentOutputValidationError`
  (raw text preserved in `logs/real-model-check.json`). The runtime's
  multi-phase turn returns prose where the typed-output contract expects
  the schema-formatted reply.
- The official `examples/sdk/structured_output.py` does not complete
  either: after ~3 min of phase retries it exited with an **uncaught**
  `TurnTimeoutError: Turn execution timed out after 90.00 seconds`
  (`logs/sdk-structured-output-example.log`) — the example catches
  `ProviderError` and `AgentOutputValidationError`, but the timeout
  escapes both.

## Verdict

**Qualified PASS.** A genuine, zero-cost, model-backed OpenMinion run
works on this VM: Ollama + `qwen2.5:3b-instruct` + the SDK complete real
turns with real model output (evidence above; nothing here is the echo
provider). Two qualifications, both measured, neither fatal:

- **Latency**: ~2–6 min per provider call, ~5–11 min per `Agent.run`,
  because the runtime sends ~1.7–3.7k-token prompts to a CPU model that
  processes ~15 tok/s and generates ~6–9 tok/s. A 4-issue scan is a
  coffee break, not a demo, unless the design trims calls/context.
- **Typed output**: `output_type` validation failed on the real run even
  though the same model answers the same schema correctly at the raw API
  level (finding K2 in `findings/findings.md`). The build should treat
  the model as a text engine and validate/extract locally, or fix the
  pipeline configuration — it cannot rely on `result.output` as shipped.

## Fallback assessment (required by the user's stop-loss directive)

1. **Switching to concept B (Documentation/Release Assistant) does not
   change the model-run requirement at all.** Same SDK, same provider,
   same "real model-backed run" gate — and B's checker-subagent design
   *multiplies* provider calls per run, which is strictly worse under
   the measured latency. B is not an escape hatch from a model problem.
2. **Portal route — what is still missing**: a team-issued
   `CORTENSOR_API_KEY` (preset `cortensor-portal`, model `oss-20b`).
   There is no self-serve signup or key page in the repo docs or the
   docs site (recon-verified); the only documented route is joining the
   Cortensor Discord and coordinating with the hackathon team, and the
   hackathon page still lists access coordination as "TBD". **Who
   approves**: the Cortensor team, manually. **Expected wait**: not
   published anywhere — honestly unknown; plan as if it may not arrive
   inside the build window. Team-documented Portal behaviour is also
   slow/unstable (480 s default timeout, no auto-retry, concurrent
   same-session requests can 502). Nobody was contacted for this report.
3. **If Portal is also infeasible — a degraded shape that still
   satisfies "real model-backed run" on this VM** (derived from the
   measurements, not optimism): a **single-step, single-issue**
   workflow — one `Agent.run` per demo, short instructions, fresh
   session (no accumulated context), no subagents or delegation, the
   model kept warm (`OLLAMA_KEEP_ALIVE`), and output handled as text
   with local JSON extraction + Pydantic validation as an explicit
   post-step instead of relying on `output_type`. Expected cost from
   the data above: ~2–4 min of inference per run at 3B. If even that
   is too slow, `qwen2.5:1.5b-instruct` (~1 GB) roughly halves model
   size under the same shape. Every element still runs a real model
   through OpenMinion; echo is used nowhere except unit tests.
