# Building Blocks Tested

Environment: Python 3.12.3, `openminion==0.1.25` from PyPI, Linux VM.

## What we used

| Building block | How StreakGuard uses it | Result |
| --- | --- | --- |
| Decorated tools `@tool` | `analyze_streaks` (READ_ONLY, idempotent), `save_report` (WRITE_SAFE, dangerous) | Registered run-scoped, cleaned up after the run |
| `forced_tools` | First turn must call `analyze_streaks` | Model cannot answer from memory |
| Action policy + `approval_callback` | Save tool pauses for an operator decision | Deny writes nothing; approve writes the file |
| Explicit `session_id` | One named session per audit | Continuity is opt-in, not accidental |
| `timeout_seconds` | Per-run deadline on `agent.run` | `TurnTimeoutError` is distinct from provider failure |
| `ProviderError` | Provider failures caught with `code`/`message` | Operator sees provider vs deadline failure |
| Echo provider | `openminion config init --provider echo` wiring check | Runtime, storage, and session work with no credentials |
| `openminion setup --list-providers` | Provider discovery without network calls | Clear credential/endpoint table |
| `openminion doctor --check-turn` | Pre-flight before the demo run | Caught our provider misconfiguration before the agent did |

## What broke or surprised us

1. **`NO_PROXY` with an IPv6 pattern crashes every provider call.**
   Our VM exports `NO_PROXY` containing `[::1]`. httpx raises
   `InvalidURL: Invalid port: ':1]'` while building its proxy patterns, and
   OpenMinion surfaces it as a generic `PROVIDER_ERROR` with no hint that
   the environment, not the provider, is at fault. Reproduce:
   `NO_PROXY='[::1]' python -c "import httpx; httpx.post('https://example.com')"`
   fails before any network traffic; the same happens inside
   `doctor --check-turn`. Workaround: `NO_PROXY=127.0.0.1,localhost`.
   Suggestion: catch `InvalidURL` during client construction and name the
   offending proxy variable in the error.

2. **Echo provider cannot prove tool use, and says so only in docs.**
   The echo run returned our prompt back with no tool call, exactly as the
   quickstart warns. Fine once known; a runtime warning on the first echo
   turn with `forced_tools` set would save a debugging cycle.

3. **A free OpenAI-compatible endpoint broke specifically on tool calls.**
   Plain chat completions succeeded; the same endpoint returned HTTP 400
   (`Invalid model or alias`) as soon as a `tools` array was present, while
   advertising `tools: true` in its model list. OpenMinion retried and then
   reported `PROVIDER_ERROR` with the upstream message intact, which made
   this diagnosable. Lesson recorded for other builders: verify tool-call
   support with a real tool payload, not the model list.

4. **`approval_callback` signature is discoverable only by trying.**
   It is called as `(tool_name, tool_args, call_id) -> bool`. The quickstart
   documents the parameter but not the callback shape; one line in the
   capability map would fix that.

## What worked well

- Run-scoped tool registration: tools exist only for the run, no global
  registry pollution between audits.
- `forced_tools` plus instructions produced the division of labour we
  wanted: deterministic tool computes, model explains.
- `doctor --check-turn` as a pre-flight is genuinely useful; it failed
  fast with the same error the agent would have hit minutes later.
