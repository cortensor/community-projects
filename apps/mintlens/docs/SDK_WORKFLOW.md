# SDK Workflow

- `agent.py` builds an OpenMinion `Agent` with three tools (`research_contract`, `check_verification`, `check_market`) wrapping a deterministic core (`mintlens.build_brief`).
- Tools are `@tool(min_scope="READ_ONLY", idempotent=True)` so the policy engine classifies them read/no-side-effects; a bare `@tool` defaults to WRITE_SAFE and stops non-interactive runs at a confirmation prompt.
- Provider: echo for plumbing, real run on Gemini via Google's OpenAI-compatible endpoint in the `openai` provider slot (no native Gemini provider in 0.1.18). Any OpenAI-compatible provider works.
- Explicit `thread_id` sessions resume history across processes (`memory_demo.py`).
- Tool results are structured dicts stamped `observed_at` for freshness verification.
- Signing/SSH tools deliberately not enabled. Read-only profile only.
