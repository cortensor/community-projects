# Building Blocks Tested

OpenMinion building blocks used or tried while building Oryn ([source repository](https://github.com/SannyDermawan/Oryn)).

| Building block | How Oryn uses it | Result |
|---|---|---|
| `Agent` + `@tool` | Typed agent, four tools, one decision per turn | ✅ Works. Accuracy depends heavily on the model, see the [provider matrix](https://github.com/SannyDermawan/Oryn#provider-matrix) |
| Permissions (`min_scope`) | `READ_ONLY` question runs freely; proposals need approval | ✅ Works as documented |
| Human approval (`approval_callback`) | Holds the proposal; the human confirms in the browser | ✅ Works. Also packaged as a [standalone example](https://github.com/SannyDermawan/Oryn/blob/main/examples/approval_gated_proposer) |
| Sessions (`session_id`) | A clarifying answer continues the same session | ⚠️ Works after phrasing the answer as an instruction; on 0.1.24 a completed turn is not replayed ([#941](https://github.com/openminion/openminion/issues/941)); 0.1.26 adds `resume=True`, which replayed it in our probe |
| Cancellation (`cancel_event`) | Stops the turn once the proposal is held | ⚠️ Saves a model call, but a tool that already ran is then recorded as not completed |
| Diagnostics (`run_state`, `stats`, `run_id`) | Shown in the workspace | ✅ Works |
| Providers (`openminion setup`) | Groq, three models | ⚠️ Works; free tier allows one or two runs a minute |
| Entry task context (`task_update`) | Not used by Oryn, but injected into every tool | ❌ Drops correct tool calls (already reported upstream) |
| Memory blocks (`memory blocks pin`) | Tried for remembering approved rules | ❌ Pinned blocks never reach a turn. Oryn keeps rules in a suite file instead |
| Scheduling (`openminion cron`) | Tried for periodic checks | ⚠️ Tested, not used: runs a model turn inside the daemon; our check needs no model |
| Tool-call limits | Needed exactly one proposal | ⚠️ No per-run cap; enforced in Oryn's adapter |
| Skills, delegation | Not needed for this workflow | Not tested |

## Findings reported upstream

| # | Finding | Original or confirming | Reproduce (no key) | Status |
|---|---|---|---|---|
| 5 | A tool that ran is recorded as "ended before tool call completed" when it sets `cancel_event`; a send or pay tool would look safe to retry | New | `python scripts/probes/cancel_after_tool.py` | **Confirmed** by a maintainer: [#1164](https://github.com/openminion/openminion/issues/1164) |
| 6 | `memory blocks pin` succeeds, but the block never reaches a turn: no supported configuration turns `memory_blocks_enabled` on | New | `python scripts/probes/memory_blocks.py` | **Confirmed** by a maintainer: [#1165](https://github.com/openminion/openminion/issues/1165) |
| 3 | Injected `task_update` turns a correct tool call into "please restate the task"; Groq also rejects some values with HTTP 400 | Confirms [#719](https://github.com/openminion/openminion/issues/719), [#718](https://github.com/openminion/openminion/issues/718), [#895](https://github.com/openminion/openminion/issues/895) | matrix case `task42-no-hardening` | Data drafted for #719 |
| 4 | A clarification answer needs an explicit instruction, and only an interrupted turn is replayed | Related to [#941](https://github.com/openminion/openminion/issues/941) | `python scripts/probes/session_continuity.py` | Documented |
| 1 | No per-run limit on tool calls | Enhancement | – | Documented |
| 2 | No ephemeral session option for stateless services | Enhancement | – | Documented |
