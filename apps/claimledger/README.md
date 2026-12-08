# ClaimLedger

Local-first adversarial claim verification for Cortensor Hackathon #5 / DoraHacks 2418.

ClaimLedger separates model extraction from deterministic evidence handling. OpenMinion extracts one atomic claim; Python reads operator-supplied local sources, computes lexical support, checks narrow contradiction signals, validates every evidence reference, and writes a complete audit only after explicit operator approval.

**A supported verdict means the supplied text meets this lexical heuristic. It does not establish semantic entailment or factual truth.**

- Public repository: https://github.com/senastor/claimledger
- Demo video: [`artifacts/claimledger-demo.mp4`](artifacts/claimledger-demo.mp4), 3m 42s, 1080p H.264 with English narration
- Hackathon: https://dorahacks.io/hackathon/2418/detail
- License: [MIT](LICENSE)

## What it does

| Stage | Owner | Behavior |
|---|---|---|
| Claim extraction | OpenMinion `Agent.run()` | Returns one validated `C001` atomic claim |
| Evidence normalization | Python | Reads local UTF-8 snapshots and assigns stable sentence IDs |
| Scoring | Python | Computes Jaccard overlap and numeric, negation, and antonym signals |
| Verdict construction | Python | Selects evidence, status, confidence, and rationale |
| Cross-record validation | Pydantic + Python | Rejects unknown references and invalid schema combinations |
| Persistence | Approved `persist_audit` tool | Validates, writes a sibling temporary file, fsyncs, then atomically replaces the destination |
| Review | Python pipeline | Adds evidence and preserves the previous audit through `parent_audit_id` |

The model cannot choose the final evidence IDs, verdict status, confidence, rationale, or persistence result.

## Requirements

- Python 3.11 or newer
- `openminion==0.1.25`
- Pydantic 2.8 or newer, below 3
- pytest 8 or newer, below 9 for the test suite

No network, credentials, or model provider is needed for `demo`, `--replay`, or the offline tests. Live mode needs an operator-provided OpenMinion configuration and provider credentials in the environment.

## Setup

Run from the repository root:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[dev]"
```

On Windows, activate with `.venv\Scripts\activate`.

## One-command demo

After setup:

```bash
python -m claim_ledger demo --approve
```

This command is fully offline. It writes:

```text
runs/demo/claims.txt
runs/demo/source.txt
runs/demo/audit.json
runs/demo/demo-summary.json
```

The demo scores three claims and persists the atomic audit selected by the pipeline. The summary reports all three deterministic results:

| Claim | Verdict | Confidence | Evidence |
|---|---|---:|---|
| The trial enrolled 240 participants. | contradicted | 0.7 | `SRC1:S001` |
| The treatment reduced symptoms. | supported | 0.6 | `SRC1:S002` |
| The therapy works for every diagnosed patient. | uncertain | 0.0 | `SRC1:S003` |

Run `python -m claim_ledger demo` without `--approve` to see the verdicts without writing `audit.json`. A `demo-summary.json` file is still produced as run metadata and clearly records `evidence_mode: replay` and `model_run: false`.

## Offline replay

Replay uses a saved extraction record and never calls a model:

```bash
python -m claim_ledger audit \
  --claim "The therapy works for every diagnosed patient." \
  --source fixtures/demo/source.txt \
  --output runs/replay/audit.json \
  --replay fixtures/demo/capture.json \
  --approve
```

The replay fixture is a seeded example of the captured output shape. Its own note states that it is not evidence of a live run. Replayed audits always record `evidence_mode: replay` and `model_run: false`.

## Live audit

Live mode requires an OpenMinion `agents.json` file and provider credentials supplied through the environment. The configuration and credentials are intentionally absent from this repository.

```bash
python -m claim_ledger audit \
  --claim "The trial enrolled 240 participants." \
  --source fixtures/live/evidence.txt \
  --output runs/live/numeric.json \
  --approve \
  --config /path/to/agents.json \
  --agent claim-ledger \
  --model deepseek-v4.1-flash-free \
  --session claim-ledger-demo-numeric
```

To produce a linked review after the symptom audit:

```bash
python -m claim_ledger review \
  --audit runs/live/symptom.json \
  --source fixtures/live/symptom_counterevidence.txt \
  --output runs/live/review.json \
  --approve \
  --config /path/to/agents.json \
  --agent claim-ledger \
  --model deepseek-v4.1-flash-free
```

The verified live run used `deepseek-v4.1-flash-free` through an operator-controlled OpenAI-compatible gateway. That gateway is not required by ClaimLedger; any configured OpenMinion provider can be used. See [EVIDENCE.md](EVIDENCE.md) for the recorded results.

## Approval and persistence

The live persistence path crosses the real SDK boundary:

```text
Agent.run()
  -> approval_callback
  -> persist_audit
  -> validated atomic JSON write
  -> caller reloads and compares the complete artifact
```

The callback grants approval only for `persist_audit` with the exact validated arguments and `approved=True`. `--approve` is the CLI expression of that operator decision. A returned tool message alone is not treated as proof of persistence.

If an OpenMinion closure judgment fails after a tool side effect, ClaimLedger checks the destination before retrying. A matching artifact completes the operation. A missing artifact permits a bounded retry with a fresh session ID. Exhausted retries remain errors; they never produce a fabricated success.

## JSONL ledger

```bash
python -m claim_ledger ledger \
  --audit runs/live/numeric.json \
  --output runs/ledger.jsonl
```

The ledger uses a file lock, normalized claim hashes, duplicate suppression, and `fsync`.

## Tests

```bash
python -m pytest -q
```

Last verified result: **33 passed**. The suite is offline. Tests that exercise the SDK boundary use a scripted loopback provider and never require external network access or API keys.

Additional boundary coverage includes:

- real `Agent.run()` extraction and persistence through the SDK seam;
- exact approval arguments and denied writes;
- atomic artifact validation;
- closure failure before a write with bounded retry;
- closure failure after a write without a duplicate retry;
- mismatched persisted artifacts rejected instead of reported as success;
- replay/live mode separation and invalid evidence references.

## Demo video reproduction

The checked-in video is the primary demo artifact. To rebuild it locally, install system `ffmpeg` with `libx264`, `flite`, and the `slt` voice, plus Python packages `Pillow`, `numpy`, and `imageio-ffmpeg`.

```bash
python -m claim_ledger demo --approve
python scripts/demo-video/render_slides.py
python scripts/demo-video/narration.py
python scripts/demo-video/encode_video.py
```

The renderer reads only the checked-in verified evidence and offline demo summary. The approved demo command writes `runs/demo/demo-summary.json`, which the renderer accepts as a fallback when no temporary video-work summary exists. Every demo-video source file is below 300 lines. Re-rendering the ten slides was verified pixel-identical against the checked-in PNGs with Pillow `ImageChops.difference`.

## Artifact layout

```text
claim_ledger/                 Application package
fixtures/demo/                Seeded offline example
fixtures/live/                Public evidence used by the live run
runs/verified/                Original machine-local live artifacts, excluded from Git
scripts/demo-video/           Offline slide and video renderer
tests/                        Offline regression suite
artifacts/claimledger-demo.mp4
artifacts/demo-frames/        Reference slide images
evidence/verified/            Portable copies of the verified live artifacts
```

`evidence/verified/` preserves the recorded verdicts, IDs, timestamps, and source content hashes. Machine-specific absolute source paths are replaced with repository-relative fixture paths. No model response or credential is included.

## Limitations

- Lexical overlap is not semantic entailment and does not prove factual truth.
- Evidence is limited to operator-supplied local text snapshots; ClaimLedger performs no web research.
- Numeric, negation, and antonym checks are narrow and can miss contextual contradictions.
- Relevance gating reduces unrelated contradictions but remains a heuristic.
- A supported verdict describes this verifier's result, not the state of the world.
- Replay and demo modes must not be presented as live model runs.
- Human review remains necessary for consequential claims.

## Submission documents

- [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) — OpenMinion surfaces exercised
- [FINDINGS.md](FINDINGS.md) — implementation and SDK findings
- [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) — product and engineering lessons
- [EVIDENCE.md](EVIDENCE.md) — reproducible commands and measured results
- [STATUS.md](STATUS.md) — current state and known issues
- [RELEASE.md](RELEASE.md) — release history
