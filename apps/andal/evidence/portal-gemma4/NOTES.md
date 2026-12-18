# Portal gemma4 bench: two nights of saturation

Runs on 2026-12-18 (evening, WIB) and 2026-12-19 (02:11–03:47 WIB, unattended, gated on a capacity probe), on Cortensor Portal `gemma4`, while Portal was saturated: qwen answered no probe all night, and single turns took up to 30 minutes.

## Calls (what the agent receives)

| | raw (one attempt) | with Andal |
|---|---|---|
| upstream calls delivered as HTTP 200 (`summary.json`) | **13/93 [8%–22%]** | **30/43 [55%–81%]** |
| first reply usable, replayed offline (`REPLAY.md`) | 13/37 | **29/37**, replay byte-identical to live: 37/37 |
| strict counterfactual on the same recorded answers | | 26/37 (+1 strict would have re-asked) |

The two rows count different things: the first counts every call each arm made; the second replays only andal-arm calls that kept a primary reply in their trace, and compares that first reply with what Andal delivered. Calls with no primary reply are skipped: 10 that Andal's quota guard refused before any attempt (Portal's free token quota for the window was used up, see below), and 2 where only the hedge backup had answered.

Live recoveries include `forced_tool_emulated` after Portal's `model_tool_contract_violation` (16), `tool_call_recovered_from_text`, failover to oss-20b, and retries after network errors.

## Tasks

| task | raw | andal |
|---|---|---|
| long_answer | pass (+1 provider_error, from a run the OS killed on the first night) | pass |
| approval | pass, timeout | pass |
| subagent | pass | provider_error (quota guard) |
| structured | invalid_output | invalid_output |
| tool_chain | provider_error | timeout |
| tool_single | canned | wrong |
| typed_args | canned | wrong |

**Task level is not proven either way:** 3/9 raw against 2/7 with Andal, N=1 per task, during saturation. Andal turned two canned replies (the model never called the tool) into tool calls that ran but produced a wrong answer; that is a different failure, not a pass. The `subagent` andal turn ended when Andal's quota guard refused further calls: the guard is doing its job (it keeps a run from spending a quota that another arm, or tomorrow, needs), and the turn paid for it.

## Ledger

`ledger.jsonl` is the gateway's whole hash-chained ledger for both nights (142 lines, anchored in `evidence/ANCHORS.md`). Its first entries come from an attempt on 2026-12-18 that the operating system killed when memory ran low.

The video was cut after the first night and shows that night's snapshot (first reply usable 4/11 → 10/11). The numbers above include both nights.
