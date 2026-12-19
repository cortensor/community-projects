# TriageMinion — an approval-gated issue triage agent on OpenMinion

TriageMinion reads issue reports from a local inbox, classifies each
one with a real model through the **OpenMinion Python SDK** (category,
severity, summary, duplicate detection, a maintainer reply draft),
stages the result as a *proposal*, and finalizes it only when a human
explicitly approves or rejects it. A scheduled re-scan processes only
new or changed issues. Nothing is ever sent anywhere: every artifact
is a local file a maintainer can inspect.

Built for **Cortensor Hackathon #5** (OpenMinion SDK track).

## Measured headline results (live runs, 2026-10-23)

On the seeded 5-issue inbox, with a local `qwen2.5:3b-instruct` model
on a 2 vCPU / ~8 GB RAM box with **no GPU**:

- **9 / 9 objective sanity checks** (categories, severity bands,
  duplicate pair) — full comparison vs the 1.5B model in
  [`docs/model-comparison.md`](docs/model-comparison.md); raw evidence
  in `logs/evidence-qwen2.5-3b-instruct/`.
- ~3.5 min per issue (181–278 s); a decided inbox re-scans in
  milliseconds with **zero** model calls.
- The malformed 5th issue is quarantined with a structured error
  record; it never crashes the run and never reaches the approval gate.

**Honest latency note:** these timings are CPU-bound and are part of
the findings, not an embarrassment to hide. The runtime composes
~2–4k-token prompts; at ~15–28 tok/s of prompt processing on this
hardware, minutes per call are physics. The architecture is shaped by
that measurement: one call per issue, fresh sessions, deterministic
local work kept off the model.

## Architecture

```text
data/inbox/*.json
  │  load + Pydantic-validate (IssueRecord)
  ├─ malformed ─────────────────► data/quarantine/<file>.error.json
  └─ valid
       │  duplicate candidates from durable memory (fingerprint + Jaccard)
       │  ONE Agent.run, fresh session, text reply        [OpenMinion SDK]
       │  extract JSON locally + Pydantic-validate (TriageDecision)
       ├─ classification failed ─► data/quarantine/<file>.error.json
       └─ TriageProposal ────────► data/pending/
             ├─ approve ─► data/outbox/ (final record) + memory updated
             └─ reject ──► data/outbox/ (final record) + memory updated
  re-scan: unchanged decided issues are skipped from memory;
  changed-after-decision issues are flagged, never silently reopened.
```

Design decisions, each forced by a Phase 1 measurement
(`logs/phase1-real-model.md`):

- **Text mode, not `output_type`.** The SDK's typed-output path
  returns prose instead of the schema on the Ollama preset (finding
  K2), so replies are extracted (`src/triageminion/parse.py`,
  string-aware balanced-brace scan) and validated locally, with at
  most one repair retry that shows the model its error.
- **Fresh session per issue.** Sessions are used for isolation, not
  continuity — accumulated context is paid for in CPU minutes.
- **Deterministic dedup.** Fingerprint + token-Jaccard candidate
  generation is local; the model confirms. A deterministic
  reconciliation in the workflow flags near-identical reports even if
  the model misses them.
- **The model proposes; the human disposes.** Only an explicit
  `approve`/`reject` command writes a final record or updates memory.

Deeper docs: [`docs/sdk-workflow.md`](docs/sdk-workflow.md) (which SDK
building blocks are used, and which deliberately are not),
[`docs/building-blocks-tested.md`](docs/building-blocks-tested.md),
[`docs/what-we-learned.md`](docs/what-we-learned.md),
[`findings/findings.md`](findings/findings.md).

## Setup from scratch

Prerequisites: Python ≥ 3.11, an Ollama install (or the project-local
copy described below), ~4 GB free disk for models.

```bash
# 1. Environment
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt        # openminion==0.1.9, pydantic==2.14.1

# 2. Ollama + model (zero-cost local route)
#    If Ollama is not installed system-wide, fetch the standalone build:
mkdir -p tools/ollama downloads
curl -fsSL -o downloads/ollama-linux-amd64.tar.zst \
  https://ollama.com/download/ollama-linux-amd64.tar.zst
tar --zstd -xf downloads/ollama-linux-amd64.tar.zst -C tools/ollama
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_KEEP_ALIVE=30m tools/ollama/bin/ollama serve &
tools/ollama/bin/ollama pull qwen2.5:3b-instruct     # ~1.9 GB

# 3. Configure the OpenMinion provider profile (writes a project-local
#    OPENMINION_HOME and raises the Ollama provider timeout to 900 s —
#    the 60 s default cannot serve CPU inference; finding K3)
scripts/run.sh .venv/bin/python scripts/configure_openminion.py \
  --model qwen2.5:3b-instruct
```

**Always invoke project commands through `scripts/run.sh`.** It strips
the proxy environment variables (HTTP(S)_PROXY / ALL_PROXY / NO_PROXY,
both cases) — in sandboxed environments the inherited `NO_PROXY` value
corrupts the local provider URL and every model call fails — and it
sets `OPENMINION_HOME` to the project-local home.

## Run it

Deterministic smoke path (no model; a clearly-labelled test double —
for plumbing checks only, never presented as model output):

```bash
scripts/run.sh .venv/bin/python examples/run_triage.py --classifier smoke
scripts/run.sh .venv/bin/python examples/run_triage.py approve ISSUE-001
scripts/run.sh .venv/bin/python examples/scheduled_rescan.py --classifier smoke
```

Live path (real model; expect ~3.5 min per new issue on CPU):

```bash
scripts/run.sh .venv/bin/python examples/run_triage.py --classifier sdk
scripts/run.sh .venv/bin/python examples/run_triage.py approve ISSUE-003
scripts/run.sh .venv/bin/python examples/run_triage.py reject ISSUE-002
scripts/run.sh .venv/bin/python examples/scheduled_rescan.py --classifier sdk
scripts/run.sh .venv/bin/python examples/run_triage.py export-memory
```

Reproduce the captured evidence run (per-model timings and raw model
replies written to `logs/evidence-<label>/`):

```bash
scripts/run.sh .venv/bin/python examples/live_evidence_run.py \
  --label qwen2.5-3b-instruct --approve ISSUE-001,ISSUE-003 --reject ISSUE-002
```

## Tests

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
```

20 unit/integration tests cover JSON extraction, schema validation,
the classifier's repair-retry, dedup, the approval gate, quarantine
(malformed input *and* classification failure), change detection, the
explicit reject path, and re-scan deltas — all against a deterministic
test double. Live-model behaviour is verified by the evidence runs
above, not by the unit suite.

## Repository layout

```text
src/triageminion/   models, workflow, classifier, parse, memory, cli
examples/           run_triage.py, scheduled_rescan.py,
                    live_evidence_run.py, real_model_check.py (K2 repro),
                    demo_script.md
scripts/            run.sh (env-safe launcher), configure_openminion.py
tests/              deterministic unit/integration suite
docs/               sdk-workflow, building-blocks-tested,
                    what-we-learned, model-comparison
findings/           findings.md — SDK bugs/rough edges with repros
logs/               phase1-real-model.md; evidence-*/ per-model live runs
data/               inbox (seeded), pending, outbox, quarantine, memory
```

`data/pending`, `data/outbox`, `data/quarantine`, and `data/memory`
contents are generated state (git-ignored); the seeded inbox and the
evidence logs are the committed record.

## Demo

[`triageminion-demo-v2-vo.mp4`](triageminion-demo-v2-vo.mp4) — 2:21
video with English voiceover, a labeled replay of the captured
2026-10-23 live evidence run (sped up; real per-issue timings shown).
