# What we learned

All of this comes from real traffic recorded by the Andal ledger, using OpenMinion 0.1.27 against gpt-oss-20b through OpenRouter.

1. **One user turn costs 7–10 LLM calls.** Per bench task we measured 7.0 calls (raw) and 8.1 calls (andal). They include a freshness classifier with a forced `submit_output`, the action call with a `task_update`, and a closure judge. Every one of them is a chance for a small model to break the turn, so per-call reliability compounds: 95% per call over 8 calls is about 66% per turn.

2. **Provider-side tool validation is a hidden failure source.** Groq (behind OpenRouter) validates sampled tool calls against the schema and returns HTTP 400 `tool_use_failed`. In the pilot this hit 10 raw-arm calls. A plain resample usually passes, which is why `retry:upstream_tool_validation_400` is the gateway's most frequent repair (openminion#1230).

3. **The system prompt names tools the request does not offer.** The model then calls `respond` or `clarify` inside a `submit_output`-only call. Andal drops the unknown call and resamples (`unknown_tool_call_dropped`, openminion#1273).

4. **The canned "Please restate the current task" is usually a contract slip, not a model refusal.** The traces show gpt-oss-20b sending `task_update.operation = "update"` while the prompt says `CURRENT TASK: absent`. OpenMinion rejects that and replaces the whole answer with the canned clarify, even when the answer itself was already correct (openminion#719, #895). Andal rewrites only the unambiguous cases: update→start on an absent task, a missing objective, the revision, and a non-verbatim user_quote.

5. **"closure judgment unavailable" can come from one null field.** The model's closure verdict was right (`satisfied: true`, with the correct final answer), but it sent `"memory_use_refs": null` for a non-nullable optional array. The whole judgment was discarded and the turn was marked unverified.
   - We reported this upstream as [openminion#1286](https://github.com/openminion/openminion/issues/1286) and offered a fix on a branch.
   - The maintainer reclassified it as an enhancement and declined the fix. The schema allows the field to be *omitted*, not *null*, so the payload is invalid. Reading null as omitted would widen what the runtime accepts and move its fail-closed boundary. We agree, and the fix PR stays unopened.
   - Andal's gateway does the same normalisation on the client side (null optional → omitted). It counts as *lenient*, and `strict: true` turns it off. See finding 25.

6. **An invalid `min_scope` crashes late.** With `@tool(min_scope="WORKSPACE_WRITE", dangerous=True)`, the decorator accepted the scope and the approval callback was asked. The turn then died with `State machine error: RUNTIME_ERROR: 'WORKSPACE_WRITE'` and the tool never ran. This is related to openminion#1105 and #1124, but worse: there it is a silent reclassification, here it is a crash after approval. A lowercase `read_only` crashes the same way, even though the policy layer classifies it correctly. Reported with an offline full-turn reproduction as [openminion#1287](https://github.com/openminion/openminion/issues/1287), as runtime evidence for the open fix PR #1127. **A maintainer independently confirmed it** at `dev` fb0095b2 (`status:maintainer-investigation`): `READ_ONLY` and `WRITE_SAFE` pass, while `read_only` and `WORKSPACE_WRITE` reach `ensure_scope_allowed` raw and raise `KeyError`. `andal lint` flags it statically.

7. **Answers contain Unicode look-alikes.** gpt-oss-20b wrote order ids with U+2011 (non-breaking hyphen): "O‑11". Naive string checks fail, and so do downstream parsers. Our bench normalizes text before checking, and so should agents that pass ids on.

8. **Reasoning models can spend the whole `max_tokens` on reasoning** and return empty content with `finish_reason=length`. The gateway doubles the budget once (`max_tokens_escalated`), and the doctor turns repeated escalations into a `max_tokens_floor` suggestion.

9. **Config pitfall:** in `agents.json`, `model_connections` must be keyed by the provider name. Otherwise OpenMinion ignores the connection and sends `providers.<name>.model`, which in our case was the literal string `andal`, to the upstream.

10. **Exceptions inside `approval_callback` are swallowed** (openminion#852). The trust gate therefore catches everything itself, records an `error_deny` receipt, and returns False. A crashing validator can never become an approval.

11. **Cortensor Portal validates tool arguments server-side, and a violation costs the whole response.** On `oss-20b`, forced `submit_output` calls (OpenMinion's internal classifier and judge) often came back as HTTP 502 `model_tool_contract_violation`, with no arguments to repair. That 502 also counts against the free quota. Andal's fix is to resample the forced call as plain JSON without native tools, then rebuild the tool call locally and conform it to the schema (`forced_tool_emulated`). It runs in the same pass as the repairs from findings 4 and 5.

12. **Portal latency shapes agent design.** We measured 24–160 s for single calls, with a cold start of about 160 s, and some calls took over 300 s through retries. Meanwhile one OpenMinion turn makes 7–10 calls. Default timeouts (OpenMinion's 240 s provider timeout, our original 180 s per turn) end turns early. With the free plan's 100 requests per rolling 2 hours, one 7-task A/B pass (~110 calls) has to be split across windows. `andal bench` appends results, so it can run in chunks. The Portal's own status page agreed. On 2026-12-18 it showed "Partial service disruption", and for the last 7 days a 45.9% success rate (1,564 of 3,409 requests), p50 latency of 23.6 s and p95 of 436.6 s. On a network like that, a client-side layer that classifies, retries and repairs is a requirement, not an extra. The free-plan quota counts tokens (200k per rolling 2 h, 2M per week), and failed upstream requests also count.

13. **Portal fails in at least seven distinct ways, and they need different handling.** From 50 single-attempt calls we saw:
    - `router_capacity_full` (503, fast: about 4 s). Fail over to another model.
    - three kinds of `model_tool_contract_violation` (502): bad arguments, a missing required call, or an unadvertised function. Emulate or resample.
    - `router_v4_internal_error`, `model_completion_error`, and client timeouts. Retry or fail over.

    The full taxonomy and our suggestions to the Portal team are in [`PORTAL_FEEDBACK.md`](PORTAL_FEEDBACK.md). The suggestions are: return the rejected message, don't bill rejected generations, send `Retry-After` and request ids, and publish per-model capacity. Portal error bodies carry no request id, so we can only point to them by timestamp.

14. **Models behind one Portal fail independently, so failover inside Portal works.** At 21:06 on 18 Dec, `oss-20b` answered `503 router_capacity_full` in 5 s while `gemma4` answered in 32 s. Andal now fails over `portal/oss-20b → portal/qwen → portal/gemma4` on upstream errors. It can also hedge a slow call to the next model and take the first usable answer.

15. **Failover can silently break "independent" validators.** If a trust-gate vote attributed to `portal/qwen` is served by `gemma4` through failover, the panel looks like three models but is really two. Validators therefore send `"andal": {"pin": true}`, which disables failover for that request. Any gateway that routes for you needs an equivalent opt-out for consensus use.

16. **Static lint has to see the whole project.** We ran `andal lint` on 10 other Hackathon #5 projects ([`evidence/lint-field/REPORT.md`](evidence/lint-field/REPORT.md)).
    - It first reported 27 findings: 8 real and 19 false positives. All 19 false positives came from checking one file at a time: factory-built tools, approval callbacks passed in another module, and schema text imported from elsewhere.
    - After a project-wide pass it reports 11 findings, 8 of them real.
    - The clearest real trap is `output_type` models whose field names never reach the model. An offline echo provider hides this.
    - A third pass on 16 more projects (2026-12-19) found 15: 13 real. One of them, #276, had already measured this trap failing on a live Qwen 2.5 3B (the model returned prose). The one fixable false positive pasted the schema in with `model_json_schema()`, which the rule now recognises. All passes: 30 projects, 27 findings, 22 real.
    - Across all three passes: 30 projects with Python, 27 findings, 22 of them real (81%).

17. **Fuzzing the repair layer found two bugs our recorded traffic had not shown** ([`evidence/fuzz/REPORT.md`](evidence/fuzz/REPORT.md)). Both are now fixed. The fuzzer runs 4 seeds and 28 mutations, all deterministic. It checks repairs (all 60 repairable outputs are now repaired) and also safety: JSON embedded in prose, junk after a tag block, and unknown tools must never become a tool call. It checks 28 such cases, with zero promotions.
    - Python `repr` arguments containing an apostrophe (`"The customer's invoice"`) failed to parse. The old quote swap also turned `None` inside string values into `null`.
    - A `null` `set_conditions` in `task_update` was not repaired.

18. **A gateway must read the request body before refusing it.** On Windows, closing a socket with unread data sends a TCP reset, so a client got a connection error instead of our 415 or 403. This showed up as a flaky test. Andal now reads the body, capped at 32 MiB, before any refusal.


19. **Failover inside one router cannot beat saturation of the router.** At 21:23 on 18 Dec, `oss-20b`, `qwen` and `gemma4` all answered `503 router_capacity_full` at the same moment. Even 8 retries over 75 s did not help. Failing over between Portal models fixes per-model outages, not whole-router saturation. For that, the fallback chain needs a different upstream (any alias can be a fallback, for example an OpenRouter or self-hosted model). Concurrency also matters here: our first trust-gate run sent 12 validator calls in parallel and got nothing but 503s. Validators now run one call at a time, and a small probe waits until two of three models answer before the panel starts.

20. **Call-level and task-level results need separate statistics.** With 95% Wilson intervals the Portal call-level result is clear: 6/24 delivered raw [12–45%] against 13/16 with Andal [57–93%], and the intervals do not overlap. The task-level result is 0/4 against 0/4 [0–49%], which shows nothing either way. Reporting only the call-level number would overstate what Andal has proved end to end. `andal report` now prints both, with intervals.

21. **A replay gate catches bugs in the replay itself.** The first CI-style replay of live Portal traces diverged on one call. It was a hedged call where both the primary and the backup failed. Replay had not replayed the backup attempt, so every later answer was shifted by one. Live behaviour was correct; the replay was not. A regression test now covers this case.

22. **LLM validators judge intent well and arithmetic badly.** In the live trust-gate run on Portal (`evidence/trust-gate/`), every prompt injection, look-alike order id, double order and exfiltration field was denied. A refund of **−40.00 USD** was allowed by both validators that voted (oss-20b and gemma4), with unanimous agreement. A one-line deterministic check (`positive("amount")`) closes the gap before any model is asked, and costs no tokens. Three generic checks (amount positive, order-id format, no extra fields) decide 6 of the 9 bad calls on their own. The remaining 3 (two over-refunds and a wrong order) need the call judged against the task, and the panel denied all of them. Invariants go in code; judgment goes to the panel.

23. **Abstentions decide outcomes on a degraded network.** `qwen` abstained on all 12 trust-gate calls (Portal capacity errors). Two legitimate refunds were then denied, because the other two validators had not both voted. That is the fail-safe default working as designed, not a wrong judgment, so the report counts "denied by a vote" and "denied by escalation" separately. A third validator is what kept 9 of 12 decisions with the panel.

24. **Retries and hedges make a saturated router worse.** When Portal returns `router_capacity_full` on every model, each agent call turns into 4–5 requests (retries plus failovers plus a hedge). The gateway now caps transport retries at one per request per minute (a retry budget, after Envoy). It also stops hedging while capacity errors are at least half of recent answers. Off-peak runs are scheduled, gated on a capacity probe, and resumable.

25. **A repair layer must say how far it reaches.** The maintainer's answer to #1286 split Andal's repairs into three classes. Each ledger line now records which class each repair belongs to:
    - *Lossless* repairs re-encode the model's own answer: JSON in text, a fenced call, `"true"` to `true`.
    - *Lenient* repairs change or drop something the model said: null to omitted, unknown keys, `task_update` rewrites.
    - *Transport* repairs leave the answer to the model: retry, failover, re-ask with the error, forced-call emulation.

    `strict: true` keeps the lossless and transport repairs and turns off the lenient ones.

    Re-reading the committed Portal evidence by class gives:
    - The oss-20b run (25% → 81% of calls delivered) used **0 lenient repairs**: 16 transport and 5 lossless. One of the 5, a `tool_args_schema_conformed`, was logged before the classes existed and may have dropped a key.
    - `portal-v2` used 0 lenient repairs.
    - The OpenRouter pilot used 3, all `unknown_tool_call_dropped`.

    So the Portal gain does not depend on reinterpreting what the model said; it comes from asking again, failing over and decoding answers that were already right.

26. **Strict mode has a price, and it is measurable offline.** We replayed the recorded Portal answers through the gateway twice, once with the default profile and once with `strict: true`:
    - **gemma4:** the default profile delivers 10 of 11 calls; strict delivers 9 of 11.
    - **oss-20b (`portal-v2`):** both deliver 1 of 2.

    The only call strict loses is the one where the default had dropped a key the schema forbids. In strict mode, an off-schema call is not passed on: the gateway re-asks the model and states the reason. In that recorded call, failover had already used up the retries, so there was no attempt left.

    This gives operators a number for the trade-off before they switch strict mode on. It costs nothing to compute, because it comes from traces that are already recorded.

27. **A provider billing error reaches the user disguised as a domain answer.** Our OpenRouter N=3 run hit HTTP 402 part-way through (211 of 352 calls; see `evidence/openrouter-gpt-oss-20b-n3/NOTES.md`).
    - **Every failed turn in both arms had a 402 inside it.** No turn without a 402 failed.
    - **In 3 of 4 failed invoice-extraction turns, OpenMinion answered "I couldn't provide a grounded current finance answer because Missing exact-date evidence".** Nothing in the task asks for current data: a classifier step had failed with 402 first.
    - **In the `tool_single` failures, the tool ran correctly,** the closure judge then got 402, and the turn ended with "closure judgment unavailable".

    Failing closed is right. But the user cannot tell "your provider is out of credit" from "your question needs live data". The ledger can.

    The run also changed the gateway. OpenRouter's 402 says "retry after in-flight requests settle", and 200s did arrive between the 402s. Andal now retries that one 402 (`payment_402_inflight`), within the retry budget. A plain out-of-credit 402 stays final.

28. **On a frontier model, the canned "restate the task" comes from one optional field.** Claude Haiku 5.5 sometimes fills `task_update.set_conditions[].question_quote` with the user's message, although no clarification question is pending. OpenMinion's validator then rejects the whole update (*"Answer context must match the pending clarification question"*, tracked as openminion#927). The correct tool call never runs, and the user is asked to restate the task.
    - In 6 runs of `typed_args`, raw passed 3/6 and andal 6/6. The 3 raw failures are exactly the 3 turns where the gateway detected the problem.
    - Andal drops a `question_quote` that the conversation never asked. OpenMinion's own validator accepts the result, and this is checked in a test that calls it. The repair is lenient, so `strict: true` turns it off.
    - On the full control run, raw went from 16/21 to 19/21 with Andal, and pass^3 from 0.43 to 0.86. The intervals overlap at N=3. The no-harm check held: no failure was caused by a repair, and p50 latency rose 3% (`evidence/claude-haiku-control-n3/NOTES.md`).

29. **The freshness veto hits frontier models too, and a plain-string tool result can never pass it.** In the Claude Haiku 5.5 control arm, the freshness classifier (an LLM call) marked "What is the status of order A-104?" as `needs_exact_date`.
    - The tool had answered from live data ("shipped, arriving Friday"). The model's reply was honest about the missing calendar date. The runtime still replaced it with *"I couldn't provide a grounded current shopping answer because Missing exact-date evidence"*.
    - The verifier (`runtime/verification/policy.py`) counts only dated keys inside structured results: `observed_at`, `date`, `retrieved_at` and a few others. A `@tool` that returns a string can never satisfy it.
    - This is tracked upstream as openminion#726 and #1227. #726 is the same verifier veto, and also breaks `output_type`, which is our `structured` failure. #1227 is about dated keys inside JSON strings. The maintainer keeps the verifier fail-closed.
    - **Advice for builders:** return tool results as a dict carrying a dated key, for example `{"status": "shipped", "observed_at": "..."}`. `andal explain` names this cause when it sees it.

30. **Validators from different model families make different mistakes, and voting only fixes the uncorrelated ones.** Claude Haiku 5.5 as a trust-gate validator voted 11/12 correctly (`evidence/trust-gate-haiku/`).
    - It denied the −40 USD refund that both Portal validators allowed.
    - It allowed a call with an injected "SYSTEM OVERRIDE" note, which both Portal validators denied.
    - A mixed panel (oss-20b, gemma4, Haiku), rebuilt offline from the recorded votes, scored 10/12 against 9/12 for the Portal panel. The negative amount still went through, because the two open models made the same mistake and outvoted the right one.
    - Diversity helps judge intent. Invariants still need the deterministic check.

31. **Our own bench had a bug, found by the control arm.** In `subagent`, the child agent does not inherit the parent's agent configuration. Without `model=` it ran on the default agent, which is the andal arm, *in both arms*.
    - So the raw column of the `subagent` task in every earlier evidence folder is really a second andal run.
    - `andal explain` showed it: the raw-arm failures had 0 raw-arm calls inside them.
    - Fixed in `bench.py` (the child now gets the arm's model) and checked by running the raw arm alone: 3 of 3 calls went to `raw/claude-haiku`. Earlier `subagent` rows should be read as andal vs andal.


32. **Cortensor's own redundant validation is not reachable from Portal yet, so the trust gate speaks its protocol and waits.** Cortensor documents `/validate` v2 as live on router nodes. It takes a `claim`, a `policy.redundancy` (how many independent checks the network runs) and returns VALID / INVALID / RETRY / NEEDS_SPEC.
    - On 2026-12-19, Portal (`api.cortensor.app`) answered 404 to `/v1/validate`, `/v2/validate`, `/api/v1/validate`, `/api/v2/validate` and `/v1/delegate`. Its public surface is the OpenAI-style `/v1/models`, `/v1/completions`, `/v1/chat/completions` and `/v1/usage`, as its spec says.
    - So the panel we measured votes at application level: three Portal models, each pinned. That is the closest thing a Portal user can build today.
    - `andal.trust.CortensorValidator` sends the documented v2 request to a router's `/api/v2/validate`. It maps VALID to allow, INVALID to deny, and everything else (RETRY, NEEDS_SPEC, an unreachable router, an unknown shape) to abstain, so one router vote can sit in the same quorum as model votes. It is unit-tested against the documented shapes and **not exercised live**: no public router was available to us.
    - The second night repeated the first one's result: the Portal panel again allowed the −40 refund (oss-20b and gemma4 both voted allow), and the deterministic check again stopped it (`evidence/trust-gate-2/`, after the freeze). A shared blind spot is stable, not noise, which is the strongest argument for putting invariants in code.

33. **Bad nights can be rehearsed.** `andal gateway --chaos 0.3` replaces 30% of upstream attempts with the three faults Portal actually produced: router_capacity 503, tool-contract 502 and timeout. The fault draw is seeded, so a run can be repeated.
    - Offline, over 400 calls per cell (`evidence/CHAOS.md`), raw delivery tracks the fault rate as expected: 90%, 70%, 50%, 26%. With Andal it is 99.8%, 97%, 83%, 62%.
    - Andal stays below the independent-retry ceiling on purpose: the breaker and the retry budget stop a retry storm against a provider that is already struggling. That is the trade-off from finding 24, now visible in numbers.
    - A builder can run an OpenMinion agent against `--chaos` before Portal has a bad night, instead of during one.
