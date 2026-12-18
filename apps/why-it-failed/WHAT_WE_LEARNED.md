# What We Learned

Feedback from building an OpenMinion 0.1.22 agent that explains failed transactions on Cortensor's chain 4485770, most useful first. Evidence and steps: [BUILDING-BLOCKS-TESTED.md](BUILDING_BLOCKS_TESTED.md) (labels BB-n, CH-n). Tracker and source of v0.1.23 to v0.1.27 read 2026-12-17. The agent ran on 0.1.22; item 1 was also reproduced on 0.1.27.

The agent works with a hosted model: two failures were explained in model-written reports on 2026-12-17 (runs [49947161970](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49947161970) and [49949307337](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49949307337)). Of the small models on a 2-CPU runner, one finished a report backed by its own tool call (run [49952708552](https://github.com/bongbongcrypto/why-it-failed/actions/runs/49952708552), about 26 minutes): right cause, wrong advice. Every model run, failed ones included, is in the run table there.

1. **Keep the cause when a block's state is pruned (BB-1).** `simulate_call` answers `RPC_UNAVAILABLE` for both an outage and "missing trie node". Pass the RPC's message through or add a code. Any tool reading past blocks here hits it, because the state window is short (CH-2). Reproduced on 0.1.27 without a model ([`repro/pruned_block.py`](https://github.com/bongbongcrypto/why-it-failed/blob/main/repro/pruned_block.py)); no earlier issue found; filed as [openminion#1229](https://github.com/openminion/openminion/issues/1229).

2. **Say on the result that the runtime stopped the turn, and why (BB-2).** The stop notice came back as `AgentOutputValidationError.raw_text`; the code was only in the session store, with `brain_status` `waiting_user`. Closely related: #1207, pull request #1212, #990, #1123; also #770, #1021.

3. **Let a formatting-only turn skip the freshness gate (BB-3).** A no-tool rewrite turn was refused for missing live data. Seen once, on the stop notice; with two real answers the same turn worked. Related: #726.

4. **Spend fewer model requests on a short turn (BB-9).** One explanation with one tool call took 5 or 6 requests and the no-tool rewrite 4 more, so a free tier ended after one or two reports. Name the limit in the 429 error too. Related: #777, #717.

5. **Never report a canned reply as `completed` (BB-8).** The stored row said `run_state: completed` next to `brain_status: waiting_user`, with no tool call made. Related: #719, #1207.

6. **Load only the tool families a project needs (BB-5).** 109 tools load in every run; the per-turn allowlist refused others in our self-test. #619 puts the cost at about 2.1k prompt tokens per call.

7. **Add a trace action to `blockchain.debug` (CH-1).** The chain's RPC returns the call tree and decoded revert reason through `callTracer` for recent transactions; the tool cannot ask for it.

8. **Record call arguments and document the session store (BB-6).** Tool results in the message store have no arguments, and when `AgentOutputValidationError` drops the metadata that undocumented store is the only record we found. Related: #1095, pull request #1096.

9. **Document the direct tool call.** 0.1.22 has the HTTP route `/v1/tools/<name>/run` and `openminion.api.operations.execute_tool_run`, which our pipeline uses; neither is in the docs. Please document and support them.

10. **Warn when the server ignores the forced tool (BB-4).** llama.cpp drops the object `tool_choice` in 9 of our runs; the `auto` fallback fires only on an exception. Related: #724, #909.

11. **Make the first local run less of a trap.** A keyless loopback server needs a dummy key (#899), and the 60 s provider, 90 s chat and 300 s brain timeouts are too short for a small CPU model (#898, #770).

12. **Feature request: `contract_read` at a chosen block (BB-7).** It reads only at `pending` on the explicit network.

13. **For Cortensor: publish the RPC's state retention and trace support (CH-1, CH-2).** We measured 127 blocks on 2026-11-17 and 28 to 30 minutes (326 to 653 blocks) on 2026-12-17; the cause of the change is unknown.

14. **For Cortensor: verify the protocol contracts or publish their ABIs (CH-4).** The explorer shows raw selectors, so we carry a local ABI registry.

Worth keeping: the hash-locked install, the explicit network with `writes_enabled: false`, real `blockchain.inspect` and `decode_calldata` answers, and the `POLICY_DENIED` refusal outside the turn allowlist.
