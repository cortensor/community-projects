# 0018. Upgrade to openminion 0.1.27

Date: 2026-12-16 · Status: accepted

Supersedes: 0015 (the version freeze; its measurements stay as published).

## Context

ADR 0015 kept openminion 0.1.23 because nothing newer existed on 2026-11-21. Four releases followed
(0.1.24 to 0.1.27, the last on 2026-12-15). A judge who installs the current SDK should be able to use this
project, and the findings in `repro/` are only useful if they still hold on the current release.

Raising the pin broke three things. Each was measured before it was changed:

1. **An explicit tool request has one form now.** Up to 0.1.23 "Call post_comment ..." skipped the freshness
   classifier. Since 0.1.24 only `tool <name> <JSON arguments>` does. With the old message the approval callback
   was never reached.
2. **A turn stops when the closure judge fails** (since 0.1.25). Before, the failure was ignored. The
   judge forces `tool_choice`, which `claude-sonnet-5-5` rejects with HTTP 400, so every drafter turn we measured
   (4 of 4) now ends "unverified". Upstream knows this area: #1021, #1119, #1130 (open on 2026-12-16).
3. **The model fills in `task_update` more often.** OpenMinion adds this optional field to each tool on the first
   call of a turn. A quote that is not in the message word for word, or a new task with no objective, ends the turn.
   Our reader message broke a sentence over two lines, and the model quoted it on one line. The first
   recording on 0.1.27 lost 4 of 6 fixture threads, 3 of them this way.

## Decision

- Pin `openminion==0.1.27`.
- The publisher message is `tool post_comment {arguments}`, with repo, number and body as JSON. The arguments now
  come from the approved draft and not from the model, so a model that rewrites the body cannot change what is posted.
  The check inside the tool stays.
- The reader and drafter messages ask the model to leave `task_update` out, which the runtime always accepts,
  and no sentence in them is broken over two lines.
- A drafter turn that ends "unverified" still counts when the model submitted a draft through the typed tool. The draft
  must pass our own checks (length, dates, mentions) and a person approves it, so the judge is not the gate.
- `fixtures/recorded/` is recorded again on 0.1.27.
- The reminder ledger stays in SQLite. Two reasons in ADR 0007 no longer hold: since 0.1.24 memory leaves out expired
  records, and `find_record_by_normalized_key` gives an exact lookup. That method already existed in 0.1.23, so ADR
  0007 was wrong to say there was none. The ledger works, is tested, and does not depend on memory behaviour that
  changed between two releases; moving it now would add risk and no function.

## Consequences

- The three repro scripts still show their findings on 0.1.27 (`docs/TEST-RESULTS.md`, "SDK 0.1.27").
- A drafter turn that ends "unverified" returns no token counts, so it is booked at the per-turn reserve
  (USD 0.02), which is more than it costs.
- Live sweep and label-agreement numbers from November stay as measured on 0.1.23. New numbers name their version.
- Cached readings stay valid: a cache entry depends on the thread, not on the SDK.

## Rollback

`git revert` the commit that raised the pin. It restores the pin, the lock file, the messages and the recordings
together; they only work as a set.
