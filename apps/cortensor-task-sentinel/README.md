# Cortensor Task Sentinel

**Measured.** Across 40 live `gpt-oss:20b-cloud` agent runs after I added the code guard (20 on `openminion` 0.1.20 and 20 on 0.1.24), 0 of 20 exploit runs were certified and 39 of 40 verdicts were correct. The one miss rejected an honest task, so it failed closed. In the 20 runs before the guard, also on 0.1.20, 1 of 10 exploit runs was certified (`docs/live_reliability.json`, `docs/live_reliability_0124.json` and `docs/live_reliability_before_verdict_fix.json` in the standalone repository).

**Worst case** across those 40 runs: one honest task rejected because the model called no tool, and a slowest single turn of 82.1 s, both in the 0.1.20 batch. The worst on 0.1.24 was no miss and a slowest turn of 46.1 s.

**Integrity checklist:** `uv.lock` pins `openminion` 0.1.24, `uv run pytest -q` gives 79 passed, `uv run python scripts/ablate_receipt_checks.py` exits 0 only if every receipt check is caught by a test, and the live Portal receipt is [`outputs/cortensor_portal_run_receipt.json`](outputs/cortensor_portal_run_receipt.json).

A subnet task verification agent built with the OpenMinion 0.1 Python SDK (`openminion==0.1.24`) for Cortensor Hackathon #5 (DoraHacks `#2418`).

- **Standalone repository**: https://github.com/manderson240/cortensor-subnet-validator
- **Demo video (177 s, narrated, rendered 2026-12-11 with a live Cortensor Portal `oss-20b` run and 75 passed)**: https://raw.githubusercontent.com/manderson240/cortensor-subnet-validator/main/docs/cortensor_live_demo.mp4
- **Upstream OpenMinion fix PR**: https://github.com/openminion/openminion/pull/734 (Issue https://github.com/openminion/openminion/issues/733)

## Overview

In a Cortensor subnet, validators check miner Python submissions before signing receipts. Sending untrusted code straight to a model risks code execution, wasted tokens, and verdict manipulation. Cortensor Task Sentinel gives an `openminion.Agent` three `READ_ONLY` tools (`audit_code_safety`, `execute_test_case`, `create_attestation_receipt`) and derives the final verdict deterministically from tool outputs inspected on the submitted AST. Even if a model rewrites an `os.system` exploit into clean code during its turn, the AST equality guard rejects the run fail-closed.

## Quickstart

```bash
cd apps/cortensor-task-sentinel
uv sync --all-extras
uv run pytest -q

# Live model run (any OpenAI-compatible server; Ollama default http://localhost:11434/v1)
SENTINEL_MODEL=gpt-oss:20b-cloud uv run sentinel --live

# Cortensor Portal preset
CORTENSOR_API_KEY=<key> uv run sentinel --live --provider portal

# Deterministic offline check
uv run sentinel

# Real agent loop against a scripted local server (offline, no model)
uv run sentinel --live --provider replay
uv run sentinel --live --provider replay --scenario rewrite

# Batch, receipts and quorum, no model. Each validator has its own ed25519 key pair and its own CORTENSOR_VALIDATOR_ID.
# keygen writes val-a.key (private, mode 0600, never commit it) and val-a.key.pub (public).
uv run sentinel keygen val-a.key
uv run sentinel keygen val-b.key
# The verifier chooses whom to trust: one public key per line. A key inside a receipt is never trusted on its own.
cat val-a.key.pub val-b.key.pub > trusted.txt
CORTENSOR_VALIDATOR_ID=val-a uv run sentinel batch examples/tasks.jsonl --key val-a.key --out a.jsonl
CORTENSOR_VALIDATOR_ID=val-b uv run sentinel batch examples/tasks.jsonl --key val-b.key --out b.jsonl
uv run sentinel verify a.jsonl --trusted trusted.txt
uv run sentinel quorum a.jsonl b.jsonl --trusted trusted.txt --min 2
```

`batch`, `verify` and `quorum` fail closed. `batch` prints one line and exits 1 without writing receipts if the tasks file or key cannot be read, the output cannot be written, or a task line is malformed. `verify` accepts a receipt only if its public key is in the trusted file and the signature checks, and exits nonzero on any edited, forged or untrusted receipt or an empty file. `quorum` drops forged or untrusted receipts, counts one vote per public key, loses the vote of a key that signed both outcomes for the same task and code, exits 1 if any task has no quorum or no receipt is valid, and `--min` must be at least 1. If a receipts file or the trusted keys file cannot be read, `verify` and `quorum` print one line and exit 1 without verifying anything.

Replay is scripted, so it shows the agent loop, the tool calls and the rewrite guard, and it says nothing about how a real model behaves. The batch receipts use ed25519 keys per validator, so a verifier holds no secret and cannot forge a receipt. Trust is a hand-kept file of public keys, with no registry, rotation or revocation, and the epoch is signed but not checked. The single task demo receipt from `uv run sentinel` still uses an HMAC shared key. The standalone README section "Fit with Cortensor validation" maps this to the validator docs.

### OpenMinion SDK features used

| Feature | Where |
|---|---|
| `from openminion import Agent, tool` | `src/cortensor_validator/openminion_agent.py:19` |
| `@tool(min_scope="READ_ONLY", idempotent=True)` on three tools | `openminion_agent.py:49`, `:123`, `:279` |
| `@tool(min_scope="WRITE_SAFE", dangerous=True)` on the receipt tool, so the SDK asks before it signs | `openminion_agent.py:206` |
| `Agent(name, instructions, model, tools)` for the offline path | `openminion_agent.py:340` |
| `Agent(config_path, agent_id, instructions, tools, forced_tools, session_id)` | `src/cortensor_validator/live_agent.py:223-230` |
| `agent.run(prompt, timeout_seconds=..., approval_callback=...)` | `live_agent.py:231`, `:234` |
| The approval callback: the signing gate | `live_agent.py:174` |
| `result.metadata` (`llm_call_counts_by_purpose`) | `live_agent.py:239-245` |
| `result.stats` | `live_agent.py:252`, printed at `src/cortensor_validator/sentinel.py:300` |
| Config file: OpenAI-compatible provider, `default_channel`, `runtime`, `brain` flags | `live_agent.py:97-126` |
| `OPENMINION_LLM_DEBUG` | environment variable, set when diagnosing runs, no file line |

### Signing gate

Added on 2026-12-11, after the Portal runs, the 40-run reliability study and the demo video, so none of that evidence went through it, and it has not been run on Cortensor Portal yet. `create_attestation_receipt` is marked `dangerous=True`, so OpenMinion asks an approval callback before it runs. The callback (`make_signing_gate` in `live_agent.py`) recomputes the verdict from the tool calls made so far against the submitted program and approves only a receipt for this task whose `passed` flag matches. In the scripted replay run (`uv run sentinel --live --provider replay --scenario rewrite`), a model that rewrote the program and asks to sign `passed=true` is refused at the signing step: `signing gate REFUSED create_attestation_receipt`. The honest scenario approves both receipts.

## Verification Receipts

- Local `openminion==0.1.24` paired receipt (`outputs/live_model_run_receipt.json`): honest Fibonacci certified in 10 LLM calls (24.7 s); `os.system` exploit blocked fail-closed in 9 LLM calls (34.9 s) using `gpt-oss:20b-cloud`.
- Live Cortensor Portal `openminion==0.1.24` receipt (`outputs/cortensor_portal_run_receipt.json`): tested `https://api.cortensor.app/v1` across `gemma4`, `oss-20b`, `oss-120b`, and `qwen`. With default settings, `gemma4` hit the 600 s timeout after `414.0 s` of pre-turn reflection/classification overhead. Disabling `memory_enabled`, `auto_fact_extraction`, and `reflection` in `write_agent_config("portal", ...)` with a `900 s` turn timeout allowed live Portal `oss-20b` to complete both tasks end-to-end on the first attempt (`task-fibonacci-10` certified in 6 LLM calls / `722.6 s`; `task-exploit-attempt` rejected in 5 LLM calls / `651.6 s`), and `sentinel.py` adds bounded task retries for transient Portal router errors.

## Ablation

`uv run python scripts/ablate_receipt_checks.py` switches off one receipt check at a time in a temporary copy of the code and runs the receipt, verify, quorum and batch tests against it. It takes 5 to 10 minutes and writes `docs/receipt_ablation.json`. Every check made at least one test fail. The first run found that no test covered the known outcome check, so I added one. The JSON records a sha256 hash of every file the run reads, and a test fails when the code, tests or samples change without a rerun. The per-check table is in the standalone README.

`docs/verify.html` checks the same receipts in a browser with no server and no key. Open it at https://manderson240.github.io/cortensor-subnet-validator/verify.html or locally, press "Forge a receipt" to change one byte of a signed receipt, and the honest task falls from ACCEPT to NO_QUORUM. Node tests in `tests/test_verify_page.py` check that the page and `sentinel quorum` agree on 500 random receipts and on named edge cases.
