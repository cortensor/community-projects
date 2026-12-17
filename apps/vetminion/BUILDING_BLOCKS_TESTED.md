# Building Blocks Tested — VetMinion on OpenMinion 0.1.26

Environment: Python 3.12.3, Linux VM (4 vCPU, ~8 GiB RAM), `openminion==0.1.26`
from PyPI. Everything below was exercised by real runs in this repo
(`python -m pytest -q` → 8 passed; CLI demos in `demo/transcripts/`).

## Agent execution (Python API)
- **Used:** `Agent(instructions, output_type=Verdict, config_path, tools, session_id, name)`, `agent.run(prompt, timeout_seconds, approval_callback)`.
- **Worked:** typed facade is clean; `AgentRunResult.output` arrives already coerced to the Pydantic model. One corrective retry on `AgentOutputValidationError` (feeding the validation error back) is easy to wire.
- **Broke / rough:** a turn is not one LLM call — the runtime fans out into reflect / entry / freshness_classify / act / judge calls. That is invisible from the Python API surface; when something fails mid-turn, mapping the failure to a phase takes source-diving (see closure judge below).

## Tools & permissions
- **Used:** five `@tool` functions; read-only ones declare `min_scope="READ_ONLY", idempotent=True`; the write tool (`write_brief`) relies on the default action policy (`require_confirm`, `allow_read_only_without_prompt: true`).
- **Worked:** read-only tools ran without prompts; the write tool invoked `approval_callback(tool_name, args, reason)` before touching disk. Denied approval → nothing written, verdict still returned (covered by tests). Exact-bytes approval (sha256 of brief+verdict) is straightforward to build on the callback.
- **Broke / rough:** tool results come back wrapped as `{"data": <value>}` and large outputs are truncated in the model context (~1.2k chars observed). Passing listing text or facts JSON through tool arguments/results breaks. We refactored to reference-based tools (`listing_id` + server-side store). Tool messages also carry `name=None`; correlating results requires joining `tool_call_id` against assistant `tool_calls` — undocumented, found by inspection.

## Structured output
- **Used:** `output_type=Verdict` (Pydantic). Runtime recovers the first balanced JSON object from prose before failing validation.
- **Worked:** coercion + `AgentOutputValidationError.raw_text` make the retry loop simple.
- **Rough:** the final text is prefixed (`openminion: {...}`), so naive `model_validate_json(result.text)` by user code fails; only the SDK's own coercion handles it. Documenting the prefix (or not prefixing structured finals) would help.

## Closure judge (finalization)
- **Used:** implicitly — every turn ends with a judge structured call (`purpose="judge"`) expecting `{satisfied, reason, next_action, final_answer}`; the judge's `final_answer` becomes the turn's final answer.
- **Broke:** with the echo provider the judge cannot judge, so the turn is stopped as "closure judgment unavailable; turn marked unverified" and the final text is replaced by that notice — even though all tools already ran and side effects happened. Our offline completer had to learn to answer judge calls (detected via `request.metadata["purpose"] == "judge"`). The judge request carries its own summary prompt, not the tool messages, so state must be carried across calls.
- **Suggestion:** when the provider is echo/demo, skip or auto-satisfy the closure judge; and document the judge contract for anyone building test doubles.

## Sessions & memory
- **Used:** `--session-id` per listing; state persists in the project state DB (`<home>/.openminion/state/openminion.db`). Project-level memory: `recall_history` tool over a JSONL ledger appended by the approved write.
- **Worked:** re-vetting Transit recognized the prior entry ("Ledger memory: 1 prior vetting(s)") across separate CLI processes.
- **Rough:** config/state placement has two roots (`OPENMINION_HOME` vs `OPENMINION_DATA_ROOT`); `config init` writes `./.openminion/agents.json` relative to CWD while `setup` writes under `$OPENMINION_HOME/.openminion/`. With a relative home path we initially nested `demo/home/demo/home/...`. Absolute paths everywhere fixed it, but the dual-root behavior is easy to trip over.

## Providers & models
- **Used:** `openminion setup --list-providers` (clear catalog); echo for offline; zai preset wired for the real-model path (`glm-4.7-flash` free tier).
- **Worked:** preset list shows credential env var + endpoint per provider; `cortensor-portal` (experimental hosted text/tool calls) and `cortensor-router` presets exist.
- **Rough:** `echo` is not a `setup` preset ("Unsupported provider preset 'echo'") — only `config init --provider echo` works; the error at least lists supported presets. The `zai` preset's recommended model is `glm-5.2` (paid); the free `glm-4.7-flash` must be selected explicitly or a zero-budget builder burns quota/balance. The list output could mark free-tier models.
- **Not tested:** Portal/Gemma4 (no access; optional for qualification per hackathon rules). Local Ollama path impractical on this VM (~0.6 GiB RAM free).

## Diagnostics
- **Used:** `openminion status readiness`, `openminion doctor --check-turn --json` (wrapped by `vetminion doctor`). Echo run: 23 ok / 3 warn / 0 fail, status ok, provider labeled demo honestly.
- **Worked:** JSON diagnostics are genuinely useful in CI-style checks.

## Timeouts & errors
- **Used:** `timeout_seconds=300` hosted / `120` echo; `ProviderError` → exit 3, `TurnTimeoutError` → exit 4.
- **Observed:** provider exceptions raised inside a completer surface as `ProviderError: ... (KeyError: 'listing_id')` — the original exception type is preserved in the message, which made debugging feasible.

## Echo provider (test double gap)
- Echo's `complete()` hard-codes `tool_calls=[]`, so no tool flow can be tested offline without monkeypatching `EchoProvider.complete`. There is no documented scripted/fake provider. Our `offline.py` is that monkeypatch, disclosed in code and README. A first-class fake provider (scripted tool calls + judge replies) would make SDK-level testing dramatically easier.
