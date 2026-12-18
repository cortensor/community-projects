Thanks for checking it at the reset boundary. Here is a bounded proposal. Proposal only, no code. No new tokens and no reply classifier: the parser, the token lists and the exact-action confirmation contracts stay as they are.

**What changes: an `unclear` reply holds the pending action for one re-ask instead of clearing it.** Replacing the task stays possible, but it has to be explicit or a second message. A pending action is never dropped without the user being told.

**1. Reset (`services/brain/post_execution/reset.py`).**
`_turn_reset_preservation` already has the parsed reply. Today `preserve_pending_confirmation` is true only for follow-up control inputs and `affirm` / `deny` / `session`. Add one case: `parsed_confirmation_reply == "unclear"` **and** the working state does not already hold a re-ask for this command. In that case:
- keep `pending_confirmation_command` and its metadata unchanged: same command id, same `pending_policy_approval_id`, same session;
- keep `goal`, plan and `last_user_input` from before the reply, as the preserving replies already do;
- set a new working-state key `pending_confirmation_reask_command_id` to the pending command's id.

If the key is already set to that command id (the user sent a second unrecognized message), reset clears the pending command as it does today. This is the explicit different-task path.

**2. Runner (`modules/brain/runner/tick/confirmation.py`, the `else:` at line 363).**
- **Held (first `unclear`):** respond with the existing confirmation prompt for the same command. The prompt lists the exact accepted choices from the current policy config (and `session` where `requires_individual_confirmation` allows it), plus one line: any other message cancels this action and starts a new request. Return `BRAIN_STATE_WAITING_USER`, set `consume_user_input_for_command`, run nothing and plan nothing. This mirrors the feasibility and continuation `unclear` branches in `input_processing.py`.
- **Second `unclear`:** call `_deny_pending_confirmation` so the approval id is resolved as `deny` instead of being orphaned. Clear the command and its metadata as today. Start the new request with a visible line in the reply: "The pending <tool> action was cancelled and not run."

**What stays the same.**
- **Binding:** the held command is the same object with the same id and approval id. Nothing is re-planned, and a later `yes` replays exactly that command once.
- **Expiry:** existing checks (for example `is_pending_extension_expired`) run before the reply is parsed, exactly as now. Holding for one re-ask refreshes no timestamp and creates no grant.
- **Denial:** `no` / `cancel` follow the current deny path unchanged.
- **Restart and replay:** the re-ask key lives in the same working state as `pending_confirmation_command`, so a restart between the re-ask and the answer re-emits the same prompt. An unrecognized reply is never permission: only `affirm` or `session` runs anything.
- **Changed task:** the old grant never crosses into a new task. The second message replaces it, with denial recorded and the user told.

**Tests**, added next to the eleven existing confirmation and replay controls, through the bridge reset as in your check:
1. pending + `sim`: the command and approval id are kept, the reply re-asks with the exact choices, the tool does not run, the goal is unchanged.
2. pending + `sim`, then `yes`: the same command id runs exactly once.
3. pending + `sim`, then `write a poem`: the approval resolves as `deny`, the notice appears, the new request proceeds, the write never runs.
4. pending + `no`: the denial path is unchanged.
5. pending + `sim`, then restart, then `yes`: the same prompt comes back and the same command runs once.
6. pending + `sim`, then expiry, then `yes`: the existing expiry behavior wins and nothing runs.
7. an individual-confirmation command + `session`: still rejected as today.

The language part of the original report (`sim` itself) stays out of scope, as you said. With this change a user who answers in another language gets the exact choices back instead of losing the action, and can then answer `yes`. Happy to adjust the re-ask limit or the notice wording before anything is written.
