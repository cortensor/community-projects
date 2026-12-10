# EnvLock Minion

**Local-first `.env` secret-leak, `.gitignore` exposure, and `.env.example` config-drift audit & remediation agent built on the OpenMinion `0.1.25` Python SDK.**

Built for **Cortensor Hackathon #5** (MIT License).

## What Problem It Solves

Repositories routinely ship with three quiet security and onboarding failures:
1. `.env` exists in the repo root without `.env` / `.env.*` rules in `.gitignore`.
2. `.env.example` accidentally contains a real-looking API key or token copied from `.env`.
3. `.env.example` drifts behind `.env`, leaving teammates missing required environment variables.

**EnvLock Minion** runs a repeatable, model-backed OpenMinion `0.1.25` workflow that scans a repository deterministically, builds a non-destructive remediation plan, and gates every disk write behind OpenMinion's runtime `approval_callback`.

## Architecture & OpenMinion SDK Usage

| Component | File | OpenMinion `0.1.25` Primitive Used |
| --- | --- | --- |
| Read-only audit tools | `src/envlock_minion/agent.py` | `@tool(min_scope="READ_ONLY", idempotent=True)` (`scan_env_hygiene`, `plan_env_remediation`) |
| Gated write tool | `src/envlock_minion/agent.py` | `@tool(min_scope="WRITE_SAFE", dangerous=True, idempotent=False)` (`apply_env_remediation`) |
| Grounded execution | `src/envlock_minion/agent.py` | `Agent(..., tools=[...], forced_tools=["apply_env_remediation"], session_id=...)` |
| Write approval gate | `src/envlock_minion/agent.py` | `agent.run(..., approval_callback=..., timeout_seconds=...)` |
| Session continuity check | `src/envlock_minion/agent.py` | Same `session_id` follow-up vs `<session_id>-isolated` turn |
| Error handling | `src/envlock_minion/agent.py` | Explicit handling of `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` |

## Quickstart (100% Reproducible, Zero API Cost with Local Ollama)

### 1. Install dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install "openminion==0.1.25" pytest
pip install --no-deps -e apps/envlock-minion
```

### 2. Configure OpenMinion with a real model (local Ollama)
```bash
ollama pull qwen2.5:1.5b
openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
```
*(Any OpenMinion-configured provider — OpenAI, Anthropic, OpenRouter, Cerebras, or Ollama — works with `--model <id>`.)*

### 3. Run unit tests
```bash
pytest -v apps/envlock-minion/tests/test_envlock.py
```

### 4. Reproduce the live model-backed Deny vs. Approve runs
```bash
# Copy the synthetic fixture (contains synthetic dummy keys only)
cp -r apps/envlock-minion/samples/leaky-repo /tmp/envlock-dryrun
cp -r apps/envlock-minion/samples/leaky-repo /tmp/envlock-apply

# Dry-run: approval_callback returns False -> zero disk mutations
envlock-minion audit /tmp/envlock-dryrun --model qwen2.5:1.5b

# Apply: approval_callback returns True -> patches .gitignore & scrubs .env.example
envlock-minion audit /tmp/envlock-apply --model qwen2.5:1.5b --apply
```

## Verified Live Run Results (`openminion==0.1.25` + Ollama `qwen2.5:1.5b`)

| Run Mode | Duration | `approval_callback` Decision | Hygiene Score (Before → After) | Findings (Before → After) | `.gitignore` Protects `.env` | Evidence File |
| --- | --- | --- | --- | --- | --- | --- |
| `--dry-run` (default) | `22.382s` | `False` (`Confirmation denied. The action was not run.`) | `0 → 0` | `8 → 8` | `False → False` | `docs/evidence/2026-12-10-dryrun-evidence.json` |
| `--apply` | `60.572s` | `True` (`apply_env_remediation` executed) | `0 → 51` | `8 → 3` *(only local `.env` kept intact)* | `False → True` | `docs/evidence/2026-12-10-apply-evidence.json` |

## Demo Video & SDK Reports

- **Demo video:** `demo/envlock-minion-demo.mp4`
- **Building blocks tested:** `BUILDING_BLOCKS_TESTED.md`
- **OpenMinion 0.1.25 field report (real bugs & rough edges):** `SDK_FIELD_REPORT.md`
