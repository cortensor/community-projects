# What We Learned — TokenGuard Minion

Full write-up with reproductions: [`SDK_FEEDBACK.md`](https://github.com/Klowor2002/tokenguard-minion/blob/main/SDK_FEEDBACK.md) in the source repo. Lines 13–14 of that file predate the PR #1 arity fix; the approval bullet below supersedes them. Headlines:

- The freshness verifier only sees dated evidence inside structured tool outputs — string results are invisible to it, and the refusal it produces names neither cause nor fix. Workaround: tools always return dicts.
- The `task_update` entry envelope silently excludes weaker models; the failure surfaces two stages later as an `output_type` validation error, masking the real cause. Surfacing the `reason_code` would fix diagnosability.
- `output_type` coercion discards the informative field-level error when the extracted-object validation fails.
- A tool-less subagent can return a runtime block notice as a completed result — indistinguishable from content without sanity checks.
- Approval callbacks must match the runtime's actual invocation arity. In openminion 0.1.21 the runtime calls the callback with a fourth `policy_facts` argument; a three-parameter callback raises `TypeError`, which the runtime converts to a `POLICY_DENIED` envelope — in the default ask mode the operator is never prompted and the brief is silently lost. Accepting and ignoring the extra argument makes the gate real; it is covered by a regression test driven through the runtime's own invoker.
- `forced_tools` does not guarantee the tool runs: a publisher run completed with zero tool calls after `forced_tools=["save_brief"]`. The gate that actually protects the write is the `approval_callback` plus a post-run side-effect check — verify the file exists, not the run state.
- Free-tier provider limits (Groq TPM, Gemini daily quota) sit below the runtime's needs; a `doctor`-level warning would close most of the gap.
- There is no CLI path to switch an agent's model; `agents.json` must be edited in two places consistently.
- What worked genuinely well: the typed error taxonomy, `subagent()` delegation, session ids and per-run diagnostics, and `openminion doctor` as a trustworthy baseline.
