# 0019. Follow-up time from a quoted post, and the maintainers' status label first

Date: 2026-12-16 · Status: accepted

Amends: 0003 (how `last_follow_up_at` is checked). 0011 (label agreement) is unchanged: it stays blind.

## Context

The quote check rejected most readings for a single reason. Of the 13 guard rejections in the live sweep of
2026-12-16, all were `follow_up_time_not_found`; in both November label-agreement test runs it was 21 of 22 and 12
of 16. The reader was asked to copy the `created_at` of the newest maintainer reminder. It found the right post
but often copied another post's time. A rejected reading is not cached, so the same thread is read again, and
paid for again, in the next sweep.

Separately, many threads already carry a status label that the maintainers set themselves
(`status:awaiting-contributor`, `status:maintainer-investigation`, ...). The sweep ignored the label and relied on the
reader's answer, even when the reader failed.

## Decision

1. **The reader quotes the follow-up; the code dates it.** `ThreadState` gains `last_follow_up_quote`
   (same length limit as the other quotes). `submit_reading` takes the quote instead of a timestamp, and the prompts
   ask for the quote only. `state.verify` finds the single post that holds the quote. It must be a maintainer post,
   otherwise the reading is rejected (`follow_up_quote_not_found`, `follow_up_quote_ambiguous`,
   `follow_up_not_maintainer`). The time then comes from that post, replacing any time the model gave.
2. **Old readings still work.** A cached reading without the quote keeps the old check: its `last_follow_up_at`
   must be the time of a maintainer post. The cache schema does not change.
3. **Label first in the sweep.** With `[labels] label_first = true` (`config/policy.toml`), a thread with exactly
   one status label that `[labels.waiting_on]` maps takes `waiting_on` from that label (`labels.py`). The dates the
   rules count from come from a reading that passed the quote check and points the same way. Without such a
   reading, they come from the newest post by the side that is owed a reply, read from the snapshot. Ready-to-verify
   still comes first. The decision carries `source: "label"`. The digest item shows `source` and `waiting_on`, and
   its line ends with "(who waits: the maintainers' status label)" in English and Malay.
4. **`followthrough agree` stays blind.** It removes status labels before the reader sees a thread (as before) and
   scores the reader's own `waiting_on`. It never calls `labels.waiting_on` or `sweep.decide_all`. A test replaces
   both with functions that fail, then runs `agree`. Otherwise a label-first agreement would only compare the
   labels with themselves.
5. **`"null"` is empty.** The reader sometimes sends the word `null` (or `none`, or an empty string) instead of leaving
   a field out. `_from_tool` treats those as empty, so one such field no longer makes the whole reading invalid.
6. Prompt tuning for this change was measured on the dev set (odd issue numbers) only. The test set is not read for
   it.

## Consequences

- A correct quote of the reminder now passes even when the model gets its time wrong, so fewer readings are thrown away
  and fewer threads are read twice.
- The prompts and the tool schema changed, so `fixtures/recorded/` was recorded again in the same commit (ADR 0012).
- For a labelled thread whose reader failed, the digest now gives an action instead of "could not be read". That
  action rests only on the label and on post times from the snapshot. The digest says so on that line.
- Undo: `git revert` the commit. `label_first = false` alone switches off point 3 without touching code.
