# VerdictGate

VerdictGate checks the cost of a token or project risk verdict **before anyone pays**. The public OpenMinion 0.1.25 `Agent` routes a local model through three read-only tools. They check service health, read the free catalog, and request the unpaid x402 quote. A fourth tool records the model's one-field review. A Python gate compares the receipts and writes an auditable decision.

The workflow matches the atomic USDC amount, chain, asset, recipient and scheme against the catalog. It stops on a bad challenge, service error, or quote above the operator's budget. `CLEAR` means the quote passed precheck. Every record keeps `payment_made` false and `risk_score` null.

The public Agent completed both fixtures and passed offline replay. The earlier live run used the SDK's internal `LLMCTL` interface to check a 20,000-unit Base USDC quote in 10.07 seconds. [Watch the 2:06 demo](demo/verdictgate.mp4) · [Earlier live archive](evidence/runs/model-live.json)

## Setup

Use Python 3.11 or newer. The captured runs and locked Linux wheels use CPython 3.13.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
```

For the exact reviewed CPython 3.13 Linux x86_64 wheels, install with `--require-hashes -r evidence/requirements-cp313-linux-x86_64.lock` instead of `-r requirements.txt`. See the [wheel review](evidence/package-static-scan.txt).

Start [Ollama](https://ollama.com/download) on loopback and make [`qwen2.5:3b`](https://ollama.com/library/qwen2.5:3b) available. With an existing local Ollama server on its default port, run `ollama pull qwen2.5:3b`. The application uses the SDK's local Ollama adapter. The [captured installation](SDK_WORKFLOW.md#local-runtime) used a workspace-only Linux runtime with cloud requests disabled.

## Run the example

```bash
.venv/bin/python -m src.precheck_agent Monad --mode agent --fixture match \
  --out runs/match.json
.venv/bin/python -m src.precheck_agent Monad --mode agent --fixture price-mismatch \
  --agent-timeout 480 --out runs/price-mismatch.json
.venv/bin/python -m src.precheck_agent replay runs/match.json
```

Both commands use real Ollama inference and reproducible HTTP observations. A completed mismatch run returns exit status 1 when the 30,000-unit challenge disagrees with the 20,000-unit catalog. Fixture runs make zero Verdict API requests. Defaults allow 150 seconds per Ollama request and 360 seconds for the Agent turn, including finalization. On four CPU cores, the matching fixture took 282.18 seconds and the mismatch fixture took 356.84 seconds with the 480-second limit above. Adjust the bounds with `--provider-timeout` and `--agent-timeout`. Add `--ollama-url http://127.0.0.1:11475` to use the port from the recording. Choose a new output path for each run.

For an offline tool-only walkthrough, omit `--mode agent`. The fixtures also include `garbage` and `down`. Run `--fixture match --budget-atomic 19999` to exercise the budget gate before the unpaid POST. The default budget is 25,000 atomic USDC, and Base USDC has six decimal places.

To check the owned API, explicitly select `--live` in place of `--fixture` with a public target. Health and catalog are fetched at most once each per run. If those gates pass, the client sends at most one unpaid POST to `/v1/verdict`. A 403 or 429 ends the workflow immediately. The supported profile is a single x402 v2 `PAYMENT-REQUIRED` header, scoped to the requested verdict URL, with the exact Base USDC payment option.

| Exit | Meaning |
|---|---|
| `0` | Completed precheck with `CLEAR`, or successful archive replay |
| `1` | Completed precheck with `HOLD` |
| `2` | Agent, input, archive or replay failure. The CLI reports the failure and holds. |

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The run archive contains the observations, SDK session and native tool evidence, timing, validated decision and a canonical SHA-256 digest. Replay re-applies the gate offline. Supply `--expect-sha256 DIGEST` to check a digest obtained separately. Replay verifies the archived observations and precheck outcome at the recorded time.

- [Public Agent matching run](evidence/runs/model-agent-fixture-match.json), [public Agent price-mismatch run](evidence/runs/model-agent-fixture-price-mismatch.json), and [offline replays](evidence/replay-facade.txt)
- [SDK workflow](SDK_WORKFLOW.md), [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md), [What We Learned](WHAT_WE_LEARNED.md), and [eight findings](FEEDBACK.md)
- [Submission draft](SUBMISSION.md), [status](STATUS.md), [release notes](RELEASE.md), and [artifact check](evidence/artifact-check-facade.txt)
