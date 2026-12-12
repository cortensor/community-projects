# Building Blocks Tested

What docstruth used from OpenMinion `0.1.24`, what worked, and what did not. Every row greps to `findings/building-blocks.jsonl` (id in the first column) or the evidence file named. Measured 2026-11-27 on macOS, Python 3.12/3.13, the built-in echo provider unless a provider is named. The only real model tried in the controlled extraction experiment was `particle-ai/particle-1:free` on OpenRouter; results do not generalise to other models.

| Block | Used for | Result | Evidence |
|---|---|---|---|
| `Agent(output_type=ClaimList)` | typed claim proposals | **Worked** on echo. **Partly** on the free model: 2 of 4 sections validated natively (one returned an empty list), 1 of 4 produced a gold-matched claim; across all four experiment arms, 11 of 15 reached sections ended in an unsalvaged `AgentOutputValidationError` (baseline arm alone: 2 of 4) starting with the `openminion:` persona prefix. After docstruth's re-prompt began quoting the error's `validation_error` (2026-11-28), every first-reply failure in three runs of the two canonical sections was recovered by that one re-prompt (6 of 6 sections) | bb-12, bb-13, `evidence/g2.json`, `evidence/live-2026-11-28/` |
| `Agent.run` / `AgentRunResult` | read the reply | **Worked**, with a quirk: `result.text` starts with `openminion: ` on the default console channel (open upstream #567); a single JSON object still validates | bb-02 |
| `subagent(...)` fan-out with `timeout_seconds` | one subagent per section in the experiment; the per-page production path ran on echo only | **Ran**, but 0 of 4 sections counted (the 3 reached all ended in `AgentOutputValidationError`; the 20-request cap hit before section 4) on the free model. Its signature has `output_type` and `timeout_seconds`, no `forced_tools` | bb-04, bb-12 |
| `forced_tools` | make the model call the checker tools | **Not demonstrated.** Set as an attribute it reaches the request payload (4 of 4 sections); enforcement was not measured, and echo never calls tools | bb-04 |
| `@tool` + action policy | read-only checker tools | **Did not work by default.** A bare `@tool` is `WRITE_SAFE`; in a headless subagent the confirmation ends in `AgentOutputValidationError` (3 of 8 sections of the first fan-out run on OpenRouter `particle-ai/particle-1:free`, `evidence/g2/day2/run1-tools-not-read-only-fanout*.json`), not a typed error. `min_scope="READ_ONLY"` removed it (a confirmation reply in 0 of the 6 sections that completed) | bb-11 |
| Typed errors `ProviderError`, `AgentOutputValidationError`, `TurnTimeoutError` | recovery ladder | **Worked**: each raised and handled | `evidence/sdk-calls.md` |
| Retry on HTTP 429 | free-tier providers | **Aggressive**: 12 requests in about 7-9 s before `ProviderError(RATE_LIMITED)`; known upstream (#717, #759) | bb-05 |
| `Agent(model=...)` on echo | probe harness | **Not allowed**: raises `ConfigError`; pass `model=None` | bb-08 |
| Turn cost / `brain.auto_fact_extraction` | LLM calls per turn | **Matches docs**: 3 calls per bare echo turn, 4th for messages of 8+ characters, removable by config | bb-03 |
| `config export` / `config import` / `config show` | `roundtrip`, `config_default` checkers | **Worked** (export is YAML only, `show` is JSON) | `docstruth/checkers/` |
| `setup --list-providers --json` | `provider_field` checker | **Worked** | `docstruth/checkers/provider_field.py` |
| each companion CLI `--help` census | `cli_accepts` + census | **Confirmed a bug** the labelling audit had found: 21 of 22 start, `sessctl` exits 1 (`ModuleNotFoundError: web3`) | bb-01, bb-09 |
| `openminion agent list` | agent registry | **Failed** on a fresh config: `no such table: daemon_registry` (draft, tracker search empty) | bb-10 |
| Free-tier providers | the extractor | **Mostly unusable**: Gemini 20 requests/day per project per model; Groq 7,000 input tokens/min was below one section's turn; one Gemini model timed out at 90 s and 300 s; Gemma 4 (`google/gemma-4-31b-it:free` on OpenRouter) returned 429 on 20 of 20 requests | bb-07, `evidence/g2.json` |

Not tested: `graph status`, `agent inspect`, `doctor --check-turn`, running `examples/sdk/*.py`, Cortensor Portal. No on-chain component and no funds were used.
