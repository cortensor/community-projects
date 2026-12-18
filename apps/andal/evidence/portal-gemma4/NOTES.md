# Portal gemma4 bench: snapshot of a run in progress

This is a snapshot taken while the bench was still running, on the evening of 2026-12-18 (WIB), during Portal saturation. One `andal`-arm turn took 27 minutes. The snapshot is refreshed before submission.

- **The ledger also holds an earlier attempt.** `ledger.jsonl` is the gateway's whole hash-chained ledger. Its first entries, from 21:44 onward, come from an attempt that the operating system killed when memory ran low. That attempt left one raw `long_answer` result, `provider_error`, which is why the raw arm shows 3 runs for 2 tasks.
- **Per-call evidence** is in `traces/` and `REPLAY.md`:
  - The first upstream reply was usable for 4 of 11 recorded andal-arm calls. Andal delivered a usable answer for 10 of 11, and the replay is byte-identical to what was delivered live.
  - Live gemma4 recoveries include `forced_tool_emulated` after `model_tool_contract_violation`, `tool_call_recovered_from_text`, and failover to oss-20b.
- **Strict counterfactual** (`andal replay --strict`): on the same recorded answers, strict mode delivers 9 of 11. The one call it loses is the one where the default profile dropped an extra key (a lenient repair). Failover had already used up the retries, so strict had no attempt left to re-ask.
- **Task level:** `long_answer` passed on both arms. On `tool_single`, the raw arm gave a canned reply and never called the tool. Its andal turn was still running when this snapshot was taken.
