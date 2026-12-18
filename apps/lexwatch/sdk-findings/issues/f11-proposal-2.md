Thanks. All three points hold. I'm dropping the one-reask rule
and the new working-state key. Proposal only; implementation stays paused
while the hold is on.

**The ordering gap is real, and it is already on `dev`.** Reset runs in
`_prepare_turn` (`services/brain/post_execution/mixin.py:199`), before
`_execute_turn` (`:586-587`). On `sim`/`ok`/`approve`, `_apply_pending_confirmation_reset`
nulls the command (`reset.py:384`), so the runner branch guard
(`runner/tick/confirmation.py:219-222`) is false and the deny at `:339`
never runs. Reset does not touch `pending_policy_approval_id`, so the id
survives. Then `confirmation.py:367-368` clears it with no deny. The policy
row stays `pending` until its TTL. The `else:` at `:363-365` also clears
without deny.

**Path that would resolve the approval first:**
1. Reset (unchanged) leaves `pending_policy_approval_id`, `pending_policy_facts`
   and the preview in state.
2. Runner load: `orchestrator.py:265` -> `state.py:143`.
3. `confirmation.process`: at `:367`, and in the `else:` at `:363`, if an
   approval id is set, call `_deny_pending_confirmation`
   (`tick/context.py:157`) before `_clear_pending_confirmation_metadata`.
4. Deny goes through `policy/adapters/brain.py:436-441` to
   `resolve_confirmation(approval_id, "deny")`, then `storage/store.py:480-564`,
   which marks the row `denied`. A later `allow_once` on it raises
   `ALREADY_RESOLVED` (`store.py:512-518`).
5. A visible line names the tool from `pending_policy_facts["canonical_tool"]`
   and says it was not run.

`tick/confirmation.py` stays the only owner. Reset can't own this: it holds
a dict, and the adapter reads the id with `getattr`.

**Persistence.** `WorkingState` is `extra="forbid"` (`schemas/state/working.py:96`)
and is restored with `model_validate` (`state.py:143`) from the
`working_state` JSON row (`session/storage/summaries.py:31-95`). My earlier
undeclared key would have broken the next load. This change adds no field;
the approval id, preview and facts are already declared (`working.py:204-206`).
Expiry, same-command binding, individual-only refusal and exactly-once stay
where they are enforced today (`store.py:519-531`, `:594-638`, `:546`,
`:655-664`; `loop/tools/confirmation.py:40-52`; `service.py:304-308`).

**Two open points:**
- `_deny_pending_confirmation` doesn't catch `PolicyControlError`, so an
  expired approval would raise at `:339` today. I'd treat EXPIRED and
  ALREADY_RESOLVED as terminal and still clear.
- I didn't find a channel that adds a notice while the new request carries
  on in the same turn. Should the deny reply return `WAITING_USER` like the
  `no` branch, or continue?

**Tests:**
1. Reset with `sim` clears the command and leaves `pending_policy_approval_id`
   unchanged (pins the invariant).
2. Bridge with `sim`: the row is `denied`, the tool doesn't run, the notice
   appears, and the id is cleared.
3. `sim` then `yes`: nothing runs and no grant exists.
4. `no` and `yes` behave as before, with one resolution and one use.
5. An expired approval then `sim`: no exception, cleared, nothing runs.
6. A restart between reset and tick: the reloaded state denies on the first
   tick.
7. `continue` with an approval id: denied before clearing.
8. Existing individual-only tests (`test_post_execution_reset.py:315`,
   `test_confirmation_replay_bridge_integration.py:250`) stay green.

No classifier, no new grants, no reask policy.

**Edit (scope limit, found after posting).** This only covers confirmations that carry a policy approval id. Only exact-authorization pairs and exact ops commands get one (`modules/policy/runtime/service.py:586-602`). The original repro uses a plain `@tool(min_scope="WRITE_SAFE")` `save_note`, which gets no approval id, so for that case `deny_confirmation` is a no-op (`policy/adapters/brain.py:440`) and the reported symptom stays: "sim" drops the pending write with no notice. Nothing is left pending in the policy store in that case, so what remains there is the missing notice. I'm not proposing a design for that part until you say whether it belongs in this issue.
