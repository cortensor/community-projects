# Day-1 spike record — real model path (2026-12-11)

Goal: prove a real model runs through the OpenMinion 0.1 Python SDK before
building OddsScout. Echo/demo providers do not count. No paid API key, no
new account.

## Sources (official)
- SDK: PyPI `openminion` 0.1.26 (github.com/OpenMinion/openminion),
  installed into `./.venv` with pip.
- Model runtime: Ollama 0.40.21 from ollama.com/download
  (`ollama-linux-amd64.tar.zst`, 1,678,084,821 bytes), extracted to
  `tools/ollama-dist/`, serving on 127.0.0.1:11434, models in `tools/models/`.
- `openminion setup --list-providers`: Ollama is the only no-credential
  provider; everything else needs an API key. Config:
  `openminion setup --provider ollama --model qwen2.5:1.5b --no-chat`.

## What happened
1. Direct Ollama check: qwen2.5:0.5b extracted `{paid_places: 3,
   participants: 1200}` correctly in 6.5 s. Model path itself fine.
2. Spike run 1 (SDK): `ProviderError: InvalidURL: Invalid port: ':1]'`.
   Cause: this VM's `NO_PROXY` contains `[::1]`/bare IPv6 entries that the
   provider HTTP client misparses. Workaround: run with
   `NO_PROXY=localhost,127.0.0.1`. (Building-block finding: local provider
   inherits env proxies and breaks on a common NO_PROXY shape.)
3. Spike runs 2–3 (0.5b): model ran (3 chat calls, ~110 s) but the runtime
   freshness classifier — the model itself — misrouted the contest prompt
   as a live-data sports/finance question and returned a canned refusal.
   Fix: prompt states the task is self-contained, text-only.
4. Spike run 4 (0.5b): extraction returned but `paid_places` was wrong
   (1200 instead of 3) and no tool call/explanation. 0.5b is too small for
   the full OpenMinion loop.
5. Spike run 5 (qwen2.5:1.5b, 986 MB): extraction fully correct
   (Winter Meme Sprint, $0 fee, $300 pool, 3 places, 1,200 participants)
   with an explanation in 192 s — **but the model did its own arithmetic,
   got it wrong (claimed 1/1200 = 0.833%; true win odds 3/1200 = 0.25%),
   and attributed the number to the tool.** Two Ollama calls also 500'd at
   60 s and were retried by the runtime.

## Verdict: PASS with a design constraint
Real model path works end-to-end through the SDK with zero credentials:
local Ollama qwen2.5:1.5b. Constraint: the model extracts and explains;
deterministic code computes and validates every number. Tool-calling by a
1.5b model inside the runtime is unreliable, so extraction uses
schema-validated `output_type`, and the write action uses a
`dangerous=True` tool + approval callback (to be exercised in the demo).

Latency note: one Agent turn ≈ 1–3 min on this VM (shared CPU, ~500 MB
free RAM). Fine for a batch scout + 1–5 min demo video; not interactive.
A hosted provider (OpenRouter free tier / Cortensor Portal) would be
faster but needs an account/key — not used without user approval.

## Skeleton demo results (same day)
- Deterministic core: 4 unit tests pass; ranking/filter/dedup demo correct
  (Tiny Sticker Jam 6.25% > Winter Meme Sprint 0.25% > Mega Logo 0.0025%;
  paid + closed dropped; ledger dedup persists across runs).
- Model e2e (`logs/demo-model-run2.log`): extracted Harbor Lights Photo
  Walk ($0, $240, 4 places, 320 participants) from unstructured text,
  ranked it 2nd at 1.25%, model brief generated. First attempt failed:
  model wrapped JSON in {"contest": {...}} and the SDK's output_type
  coercion discarded the reply; fixed with tolerant parsing + one retry.
- Approval gate (`logs/demo-approval-run1.log`): dangerous=True
  mark_entered tool invoked the approval callback, ledger written.
- Restart model server: `OLLAMA_MODELS=$PWD/tools/models
  OLLAMA_HOST=127.0.0.1:11434 tools/ollama-dist/bin/ollama serve`
