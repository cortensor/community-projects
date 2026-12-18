# Building Blocks Tested

What this project used of OpenMinion 0.1.22 and of Cortensor's chain 4485770, what worked, and what did not. Written 2026-12-17.

**Result.** Two runs on 2026-12-17 produced model-written reports with Gemini 3.6 Flash, each backed by a working `blockchain.inspect` call made in the model's own turn:

- run [49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970), `0x6410b9f3...`: `SessionQueue.end2(172, 2378, true)`, "The task is already ended", 562 s of model time;
- run [49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337), `0x91d84f60...`: `SessionQueue.end2(115, 5105, false)`, "The task is not committed status", 441 s. The other two failures in that run hit the provider's rate limit and got the rule text, which the reports say.

One runner-local model, with no key, produced one too: run [49952708552](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49952708552), Granite 4.0 H Tiny, `0xbcb584e5...`, `CognitiveLevel.reportTaskCompletion(0x0000...0000, 0, false, 0)`, "CL: Node not registered", 1553 s of model time. Its cause is right and its advice is not: it says nobody has to act, although the sender passed the empty address. Reports now flag that disagreement with the fixed rule.

## Setup and evidence labels

- **Labels:** **seen once** = one run; **read in source** = not run; **related** = likely the same cause, not proven.
- **OpenMinion:** the agent runs on 0.1.22; BB-1 was also reproduced on 0.1.27 (`repro` workflow). Both are installed from the hash lock [`ci/openminion.lock.txt`](https://github.com/bongbongcrypto/why-it-failed/blob/main/ci/openminion.lock.txt) or [`ci/openminion-0.1.27.lock.txt`](https://github.com/bongbongcrypto/why-it-failed/blob/main/ci/openminion-0.1.27.lock.txt) (built from each tag's `uv.lock`) with `pip --require-hashes --no-deps --only-binary=:all:` on GitHub Actions `ubuntu-24.04`. For every other finding, later versions: release notes and source only.
- **Model:** runner-local Qwen3 1.7B, Qwen3 4B and Granite 4.0 H Tiny on llama.cpp b12470 on the same 2-CPU runner (`custom-openai-compatible` preset); hosted Gemini 3.6 Flash on the free tier (`gemini` preset). Run IDs are this repository's Actions runs.
- **Tracker:** `openminion/openminion`, searched 2026-12-17.

### Every model run

| Run | Date | Outcome |
|---|---|---|
| [44081249966](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44081249966) | 2026-11-17 | No model request: provider error, API key missing (#899). |
| [44081486923](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44081486923) | 2026-11-17 | Provider request timed out. |
| [44085080699](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44085080699) | 2026-11-17 | `TurnTimeoutError` after 900 s, 0 model tool calls. |
| [44089811603](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44089811603) | 2026-11-17 | 2 tool calls, then prose that failed `output_type` validation. |
| [44093117297](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44093117297) | 2026-11-17 | `TurnTimeoutError` after 2400 s, 0 model tool calls. |
| [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835) | 2026-11-18 | Runtime stop after 1512 s and 3 tool calls (BB-2); rewrite refused (BB-3). |
| [49934324196](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49934324196) | 2026-12-16 | Qwen3 4B: `TurnTimeoutError` after 3600 s, 0 stored model tool calls. |
| [49944413190](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49944413190) | 2026-12-17 | Granite 4.0 H Tiny: prose answer after 892 s; cancelled by us during the rewrite. |
| [49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970) | 2026-12-17 | Gemini 3.6 Flash: **model-written report**, 1 tool call, 562 s. |
| [49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337) | 2026-12-17 | Gemini 3.6 Flash, 3 failures: 1 **model-written report**, 1 canned reply then HTTP 429 (BB-8), 1 HTTP 429. |
| [49951382538](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951382538) | 2026-12-17 | Gemini 3.6 Flash: HTTP 429 after 45 s, 0 model tool calls. |
| [49951687832](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951687832) | 2026-12-17 | Granite 4.0 H Tiny: typed answer after 222 s, but 0 model tool calls; our kill check refused it. |
| [49952708552](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49952708552) | 2026-12-17 | Granite 4.0 H Tiny, prompt that asks for the tool call first: **model-written report**, 1 tool call, 1553 s; wrong advice (see Result). |

Runs [44108597054](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44108597054), [44111235899](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44111235899), [44209554564](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44209554564), [44214675665](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44214675665) had no model (`NO_MODEL: true`).

## Blocks used

| Block | Result |
|---|---|
| Hash-locked install | Worked in every run. |
| `openminion setup --no-chat` plus `agents.json` | Worked, with a placeholder key for the keyless local server (#899). |
| `runtime.tools.blockchain` (`rpc_url`, `chain_id`, `writes_enabled: false`) | Worked: real receipts, calldata, simulations. |
| `blockchain.inspect` (`receipt`, `transaction`) | Worked. |
| `blockchain.debug` (`decode_calldata`, `decode_revert`, `simulate_call`) | Worked, except `simulate_call` at a pruned block (BB-1). |
| `openminion.api.operations.execute_tool_run` | Worked for tool reads outside a model turn; found in source. |
| `Agent(...)` with `tools=`, `forced_tools=`, `output_type=` | Typed output worked with Gemini after a rewrite turn (BB-3), and directly with Granite 4.0 H Tiny in runs [49951687832](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951687832) and [49952708552](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49952708552). `forced_tools` worked with Gemini; the local server ignored it (BB-4), and Granite made no tool call in [49951687832](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951687832). |
| Per-turn allowlist `Agent(tools=[...])` | Refused other tools (BB-5). |
| Session store `state/openminion.db` | Worked; undocumented (BB-6). |
| `gemini` provider preset | Worked until the free tier's rate limit (BB-9). |

Not used: skills, delegation, scheduling, MCP. Memory was not configured; default capture still stored 5 candidates per turn (run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835)).

## Findings in OpenMinion

### BB-1. `simulate_call` at a pruned block returns `RPC_UNAVAILABLE`, the same as an outage

An agent cannot tell "the node no longer keeps that state" from "the RPC is down".

- **Version:** seen on 0.1.22 and **reproduced on 0.1.27** (run [49951855335](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951855335)); `tools/blockchain/debug.py` is byte-identical at v0.1.22, v0.1.27, `main` and `dev`.
- **Environment:** as above; `rpc_url` `https://mainnet1-rpc.cortensor.org`, `chain_id` 4485770.
- **Steps:**
  1. In `agents.json` set `runtime.tools.blockchain` to `{"enabled": true, "rpc_url": "https://mainnet1-rpc.cortensor.org", "chain_id": 4485770, "writes_enabled": false}` and `action_policy` to `{"mode": "auto", "default_action": "require_confirm", "allow_read_only_without_prompt": true}`.
  2. Call `blockchain.debug` with `{"action": "simulate_call", "from_address": "0x0000000000000000000000000000000000000001", "to_address": "0xb9de2aa9b1e7f5615906e2ba1f9cdbf0b3edf175", "data": "0x", "value_wei": "0", "block_identifier": "2840983"}`. Any block older than the RPC's state window (CH-2) does.
- **Short reproduction, no model and no key:** [`repro/pruned_block.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/pruned_block.py) (workflow `repro`) asks for a similar harmless call (to `0x00...01`, empty data) at a recent block, at an old block, and through an address where no RPC listens. On 0.1.27 the first succeeds; the other two return the same `RPC_UNAVAILABLE` with the same details.
- **Expected:** an error that tells a pruned block from a network failure.
- **Actual:** `RPC_UNAVAILABLE` with `details: {"operation": "simulate"}` only. The RPC said `missing trie node ... is not available` (code -32000); the `except (OSError, ValueError, Web3Exception)` branch drops it.
- **Impact:** the normal case for a failure explainer, since the state window is short (CH-2).
- **Seen:** in runs [44209554564](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44209554564), [44214675665](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44214675665) (no model), [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835) and [49934324196](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49934324196) (model): same block 2840983, same answer, status 400.
- **Evidence (run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835), our pipeline's direct-call log, calldata shortened):**

```
"arguments": {"action": "simulate_call", "block_identifier": "2840983", "data": "0x<calldata>", ...}
"content": "{\"details\": {\"operation\": \"simulate\"}, \"error_code\": \"RPC_UNAVAILABLE\", \"state\": \"failed\"}"
```

  The RPC's own answer to `eth_getBalance` at a pruned block: code -32000, `missing trie node <state root> (path ) state 0x<state root> is not available, not found`.
- **Existing report:** none found (searched `RPC_UNAVAILABLE`, `missing trie node`, `simulate_call`, `pruned`, `historical state`). Filed on 2026-12-17 as [openminion#1229](https://github.com/openminion/openminion/issues/1229).
- **Workaround:** the pipeline reads one balance at that block itself and maps "missing trie node" to `state_missing`.

### BB-2. A runtime stop surfaces as `AgentOutputValidationError`; the stop code is only in the session store

Code that retries on a validation error treats the runtime's stop notice as a model answer.

- **Version:** 0.1.22. The duplicate-tool-call branch of `modules/brain/loop/adaptive/finalization.py` has the same text and code at v0.1.27; the closure helper it calls changed only for closure-judge exceptions.
- **Environment:** as above; `Agent(..., forced_tools=["blockchain.inspect"], output_type=<pydantic model>)`, timeouts 3600 s.
- **Steps:** the `explain` workflow, provider `local`, one failed transaction (run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835)). It needs a model that repeats a tool call, so it is not deterministic; #1207 shows a scripted server for a similar state.
- **Expected:** a typed answer, or an error that says the runtime stopped the turn and why.
- **Actual:** after 1512 s `Agent.run` raised `AgentOutputValidationError` whose `raw_text` was the 89-character notice `openminion: [act] repeated identical tool calls detected without reaching a final answer.`
- **Impact:** our rewrite step took the notice as an answer (BB-3). We now read the stop code from the store first (commit [`7601437`](https://github.com/bongbongcrypto/why-it-failed/commit/7601437)).
- **Evidence (stored message, run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835)):** `error_code: act_adaptive_duplicate_tool_calls`, `brain_status: waiting_user`, `brain_working_status: active`, `inference_steps: 8`, `tool_calls_count: 3`. Calls: `blockchain.inspect` receipt (ok); `blockchain.debug` `decode_revert` (ok, kind `unknown`; the echoed `raw_data` suggests only the 4-byte selector was passed); `blockchain.inspect` failed, `RPC_UNAVAILABLE`, operation `chain_read`. Fixture: [`tests/fixtures/openminion/model_turn_44210117835.json`](https://github.com/bongbongcrypto/why-it-failed/blob/main/tests/fixtures/openminion/model_turn_44210117835.json).
- **Seen once.** Separately, in run [44089811603](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44089811603) the model's prose answer failed `output_type` validation.
- **Existing reports (open):** closely related #1207 (unfinished turns reported as completed) and pull request #1212 (exposes `brain_status`). With `output_type` the caller gets the exception instead of the result, so #990, #1123 and pull request #1001 matter too. Also #770, #1021. None released up to v0.1.27.

### BB-3. A no-tool rewrite turn can get the freshness refusal

A formatting-only turn was refused as if it asked for live data.

- **Version:** 0.1.22; the refusal's `verification/policy.py` is byte-identical at v0.1.27.
- **Steps:** after BB-2, a second `Agent(tools=[], output_type=...)` turn on the first turn's `raw_text`, with the instructions "You rewrite an answer about a failed transaction as one JSON object. Keep its meaning; add nothing." (`FORMAT_INSTRUCTIONS` in [`wif/agent.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/wif/agent.py)).
- **Expected:** the text as the typed object, or an error.
- **Actual:** after 148 s, 2 inference steps, 0 tool calls: "I couldn't provide a grounded current other answer because Missing live-data evidence for a freshness-sensitive answer..".
- **Limit:** the input was BB-2's stop notice, not a real answer. **Seen once.** With real answers the same rewrite turn worked, in runs [49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970) and [49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337): the model had answered with JSON under other key names, and the rewrite returned the typed object.
- **Existing reports (related, open):** #726, #835, #809. The same `policy.py`, failing in the other direction: #478.

### BB-4. llama.cpp ignores the object form of `tool_choice` that `forced_tools` sends

Nobody is told that the forced tool was not forced.

- **Version:** 0.1.22, llama.cpp b12470.
- **Steps:** local-provider `explain` with `forced_tools=["blockchain.inspect"]`; read the server log step.
- **Expected:** the first call is forced, or OpenMinion falls back to `auto` and says so.
- **Actual:** `W Wrong type supplied for parameter 'tool_choice', using default value: [json.exception.type_error.302] type must be string, but is object`. The request still succeeds, and the `auto` fallback fires only on an exception (`should_retry_with_auto_tool_choice`, `providers/openai/adapter.py`).
- **Impact:** counting "forced" calls is wrong here. We count calls that worked, forced and chosen apart (commit [`4cb0b8c`](https://github.com/bongbongcrypto/why-it-failed/commit/4cb0b8c)), and on this runner count all as chosen (commit [`7601437`](https://github.com/bongbongcrypto/why-it-failed/commit/7601437)).
- **Seen in 9 runs** (1 to 6 lines each): [44081486923](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44081486923), [44085080699](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44085080699), [44089811603](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44089811603), [44093117297](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44093117297), [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835), [49934324196](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49934324196), [49944413190](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49944413190), [49951687832](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951687832), [49952708552](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49952708552).
- **Existing reports (related, open):** #724, #909; pull request #1128 only warns on unregistered names.

### BB-5. All 109 tools load whatever the config says

A project that needs two read-only tools still loads and advertises all 109.

- **Version:** 0.1.22; 111 tools load on 0.1.27 (run [49951855335](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49951855335)), and `base/config/runtime/tools.py` is identical there. `runtime.tools` configures seven families and has no key to leave others out.
- **Steps:** run any `explain` job; the log shows `'tools_loaded': 109`.
- **Expected:** a way to load only the needed tools.
- **Actual:** 109 tools in every explain run, with or without a model.
- **Impact:** #619 measures the inactive-tool directory at about 2.1k prompt tokens per call. The per-turn allowlist is the only limit we found (agent-identity `allowed_tools` not checked).
- **What worked:** the `audit` workflow (run [44110493393](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44110493393), no model) refuses `exec.run` and `file.read` with `POLICY_DENIED`. In the model runs whose message store we dumped, every stored call was an allowed tool. The scope is a Python ContextVar: it holds in `asyncio.to_thread` and, as with any ContextVar, is not inherited by a plain `threading.Thread`.
- **Existing report:** related #269 (closed, `Agent(tools=[])`); none for a config switch (searched `tools_loaded`, `109`, `tool families`, `exclude`).

### BB-6. The message store's tool results carry no call arguments, and the store layout is undocumented

From the stored messages you can see what each tool returned but not what the model asked for.

- **Version:** 0.1.22.
- **Steps:** open `state/openminion.db` read-only; read `messages.metadata_json.tool_results` and `error_code` ([`wif/omtrace.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/wif/omtrace.py)).
- **Expected:** a documented record of each call with its arguments.
- **Actual:** no `tool_results` entry has an arguments field. A success echoes `data.action` and its own result; a failure names only the failed operation. We did not read the tool runtime's separate audit store, which may hold more. Abridged excerpt (run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835)): `{"tool_name": "blockchain.inspect", "ok": false, "error_code": "RPC_UNAVAILABLE", "data": {"error": {"details": {"operation": "chain_read"}, ...}}}`.
- **Impact:** a failed call is labelled only by operation. `AgentRunResult.metadata` also carries `tool_results`, but `AgentOutputValidationError` drops it (#990, #1123), so then the store is the only route we found.
- **Seen once** (run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835)).
- **Existing reports (related, open):** #1095 (metadata undocumented; pull request #1096), #990, #1123.

### BB-7. Feature request: `contract_read` at a chosen block

On the explicit network `blockchain.inspect` `contract_read` always reads at `pending` (`tools/blockchain/runtime.py`, read in source at v0.1.22 and v0.1.27), so state before a failure cannot be read with it. The resolved-contract path reads at the latest block seen when the call runs (`inspect_resolved_contract` without `block_number`), so it cannot read a past block either. We use `simulate_call` of a view function instead (BB-1 for old blocks). No existing request found.

### BB-8. A fresh session can answer with a canned "restate the task" reply and still report `completed`

- **Version:** 0.1.22, Gemini 3.6 Flash, run [49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337), second failure (`0xabb12ad2...`), a 2362-character first message.
- **Expected:** the forced `blockchain.inspect` call, then an answer.
- **Actual:** "I could not safely update the task conditions. Please restate the current task and its required conditions." after 139 s, 3 model requests and 0 tool calls. The stored row says `run_state: completed`, `finish_reason: stop`, but `brain_status: waiting_user`.
- **Existing reports (open):** #719 has the cause; #870, #895, #1130. **Seen once;** we add the Gemini case.

### BB-9. One short turn costs several model requests, so a small quota ends quickly

Measured from `llm_call_counts_by_purpose` in the message store, 0.1.22, Gemini:

| Turn | Requests | By purpose | Time |
|---|---|---|---|
| Explain, 1 tool call ([49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970)) | 5 | entry, freshness, act, judge, reflect | 283 s |
| Explain, 1 tool call ([49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337)) | 6 | entry, freshness, act 2, judge, reflect | 272 s |
| Rewrite, no tools (both runs) | 4 | entry 2, freshness, reflect | 278 s, 169 s |

- **Impact:** one report took 9 or 10 requests. The next failure in the same run then ended on HTTP 429, and so did a later run. Whether that was a per-minute or a daily limit we could not see: the error gives no limit name.
- **What we did:** repeat the four answer keys at the end of the message, to avoid the rewrite turn. Not yet shown to work (the next Gemini run hit the limit).
- **Existing reports (open):** #777 (redundant calls per turn), #717 (retry ignores `Retry-After`).

### Other observations

- `decode_calldata` returns integers as decimal strings; worth stating in its schema ([`tests/fixtures/openminion/decode_calldata_0x8b31a892.json`](https://github.com/bongbongcrypto/why-it-failed/blob/main/tests/fixtures/openminion/decode_calldata_0x8b31a892.json)).
- Timeouts: [`wif/omconfig.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/wif/omconfig.py) raises `providers.<name>.timeout_seconds`, `runtime.brain_turn_timeout_seconds` and `runtime.chat_turn_timeout_seconds` (which one mattered was not tested). The defaults (60 s, 300 s, 90 s) are too short for a 1.7B model on a CPU runner; related #898, #770.
- `openminion setup` needs a credential even for a keyless loopback server (#899; run [44081249966](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44081249966)).

## Findings about Cortensor's chain 4485770, RPC and explorer

RPC `https://mainnet1-rpc.cortensor.org`, explorer `https://explorer.cortensor.network` (Blockscout API v2).

### CH-1. The RPC returns full call traces for recent transactions

Our README and SPEC said there were no trace methods; that was wrong and both are now corrected.

- **Measured 2026-12-17:** `debug_traceTransaction` with `{"tracer": "callTracer"}` on recent failed transactions returns the call tree (`calls`, `from`, `to`, `input`, `output`, `error`) and a decoded `revertReason`, for example "The task is not committed status" with 6 inner calls.
- Outside the state window it answers `required historical state unavailable (reexec=128)`. `trace_transaction` answers `-32601`. Client: `nitro/v3.11.0-a618155/linux-amd64/go1.25.11`.
- **Impact:** inner calls and revert text in one request. `blockchain.debug` has no trace action, so our pipeline reads it with its own client ([`wif/trace.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/wif/trace.py)).

### CH-2. How long the RPC keeps state changed between our two measurements

Neither figure is documented, so a client has to measure it.

- **2026-11-17:** state at 127 blocks back answered; 128 back gave `missing trie node`. From block timestamps, 127 blocks spanned about 10 to 34 minutes that day depending on the hour.
- **2026-12-17:** bisections through the day found the oldest answering block 326 to 653 blocks behind head, each time 28 to 30 minutes back (for example 326 blocks over 1679 s, 396 over 1772 s, 653 over 1790 s).
- **Reading:** a block count on the first date, about half an hour of time on the second. Why it changed is unknown. `debug_traceTransaction` reports `reexec=128` outside the window.

### CH-3. The failure list has to come from the RPC; batched receipts work

- **Measured 2026-12-17:** a JSON-RPC batch of 40 `eth_getBlockReceipts` calls returned 80 receipts in one request (one type `0x6a` system transaction and one type `0x2` per block). A scan of 2,000 blocks found 317 failed user transactions out of 2,001 ([`repro/failure_rate.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/failure_rate.py), recorded in [`repro/failure_rate-2026-12-17.txt`](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/failure_rate-2026-12-17.txt)). Type `0x6a` must be skipped.
- The explorer's `/api/v2/transactions` had no confirmed failed-only filter (2026-11-17).

### CH-4. The explorer keeps decoded revert text, but protocol contracts are unverified

- **Measured 2026-12-17**, `GET /api/v2/transactions/<hash>` for a month-old transaction: `status: "error"`, `revert_reason` decoded as `Error(string)`, `decoded_input: null`, `method` a raw selector, target `is_verified: false`; header `x-ratelimit-limit: 3000`. `/api/v2/smart-contracts/counters`: 91 contracts, 17 verified (also 17 on 2026-11-17).
- **Impact:** without verified contracts the explorer shows a raw selector, so we keep a local ABI registry (`abi/cortensor/`, SPEC section 4).

## Not done yet

No model-written report with good advice from a runner-local model (run table); only one hosted provider tried, and not Cortensor Portal (no access); the Arbitrum Sepolia test contract is not deployed.

## Commands to reproduce

- BB-1 on the newest release: the `repro` workflow, or [`repro/pruned_block.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/pruned_block.py).
- BB-1 to BB-6: the `explain` workflow, provider `local`, with a failed transaction hash; run [44210117835](https://github.com/bongbongcrypto/why-it-failed/actions/runs/44210117835) is the recorded example (`tests/fixtures/openminion/`). BB-5 self-test: the `audit` workflow, job `allowlist`.
- CH-1 to CH-3, Python standard library only:

```python
import json, urllib.request
RPC = "https://mainnet1-rpc.cortensor.org"
def rpc(body):
    req = urllib.request.Request(RPC, json.dumps(body).encode(), {"content-type": "application/json", "user-agent": "check/1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)
call = lambda m, p: rpc({"jsonrpc": "2.0", "id": 1, "method": m, "params": p})
head = int(call("eth_blockNumber", [])["result"], 16)
# CH-3
got = rpc([{"jsonrpc": "2.0", "id": i, "method": "eth_getBlockReceipts", "params": [hex(head - i)]} for i in range(1, 41)])
failed = [x["transactionHash"] for g in got for x in g.get("result") or [] if x["status"] == "0x0" and x["type"] != "0x6a"]
# CH-1
if failed:
    print(call("debug_traceTransaction", [failed[0], {"tracer": "callTracer"}])["result"].get("revertReason"))
# CH-2
answers = lambda back: "result" in call("eth_getBalance", ["0x" + "0" * 40, hex(head - back)])
low, high = 0, 100000
while high - low > 1:
    mid = (low + high) // 2
    low, high = (mid, high) if answers(mid) else (low, mid)
print("state window: head -", low)
```

- CH-4: `curl -s https://explorer.cortensor.network/api/v2/transactions/<hash>` and `curl -s https://explorer.cortensor.network/api/v2/smart-contracts/counters`.
