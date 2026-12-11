# Building blocks tested

Setup for every run below: `openminion` 0.1.26 from PyPI, Python 3.13, Ollama serving `qwen2.5:3b` (4-bit, tool calls on) on an 8-core CPU-only machine, no hosted model, no API key. Cortensor Portal and Gemma4 were not tested: there was no Portal access, and the entry is meant to run with nothing but a local model.

| Building block | Used for | Result |
|---|---|---|
| Execution (`Agent.run`) | One turn per request, plus a correction turn | Worked. A tool turn took 90 to 220 s on an idle CPU box and much longer when the machine was busy. |
| Models (Ollama provider) | A small local model | Worked after raising the provider timeout. The default `timeout_seconds` of 60 for Ollama failed a normal tool turn with `ProviderError: TIMEOUT`. Set to 600. |
| Tools (`@tool`) | `check_token`, `scan_wallet` (read-only), `watch_token` (writes a file) | Worked. Argument names mattered: the model called `watch_token` with `mint_address` when the parameter was `mint`, so the parameter was renamed to match what the model reaches for. |
| Permissions | `min_scope="READ_ONLY"` runs without a prompt; a tool with no scope asks first | Worked. `approval_callback` was called with the tool name and arguments. Answering `n` kept the file untouched; answering `y` wrote it. |
| Forced tools (`forced_tools=`) | Make the first step a call to the right tool | Worked, and was needed. Without it the 3B model twice answered a wallet request with "please provide the address" and never called the tool. |
| Sessions (`session_id`) | A correction turn and a later `watch` turn in the same conversation | Worked. The correction turn saw the first reply. |
| Structured output (`output_type=`) | A `Brief` model with headline, summary and look-first | Did not work with this model. Three attempts failed: once the reply was prose in the wrong format (`AgentOutputValidationError`, a good error with `raw_text`), and twice the runtime replaced the answer with its own freshness refusal (see What We Learned), even for a plain prompt with no tools. Dropped in favour of plain text plus checks in the app. |
| Timeouts (`timeout_seconds`, `TurnTimeoutError`) | Bound each turn | Worked for the exception. The abandoned request kept running inside Ollama (see What We Learned). |
| Diagnostics (`AgentRunResult.stats`) | Counting model calls and tokens | Worked: one tool turn is about 7 model calls and 10,000 to 14,000 input tokens. |
| Memory, skills, tasks, delegation, MCP, A2A, daemon, cron | not used | Not tested. |

## What the checks around the SDK caught (real runs)

- The model changed the case of a letter in a 44-character address, and once passed a base64 string as an address. The address guard repaired the first and refused the second.
- The model called a token "considered safe" in two separate runs. The grounding check rejected both and sent a correction turn.
- A model that left out a high-risk token, or left out that an address could not be checked, was rejected the same way.
- When two correction rounds were not enough, or the provider timed out, the app printed a plain brief built from the same facts and said why.

Unit tests: 28 tests, no network, no model (`pytest`). They cover the rule engine, parsing a real CoinGecko response, the grounding check, the address guard, the ledger, the watchlist tool and the fallback brief.
