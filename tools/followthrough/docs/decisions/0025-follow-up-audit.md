# 0025. Follow-up audit: FOLLOW_UP_DUE re-checked against the GitHub timeline

Date: 2026-12-16 · Status: accepted

## Context

The label agreement (ADR 0011, 0020) says how often the reader's `waiting_on` matches a status label. It does not
say whether a FOLLOW_UP_DUE item in a live digest was right: did a maintainer ask the contributor something, did
the contributor stay silent, and was the request at least `follow_up_days` old? Since ADR 0019 most FOLLOW_UP_DUE
items come from a status label, not from a reading, so a check of those items is mostly a check of the label-first
path.

## Decision

`scripts/follow_up_audit.py` takes one live `digest.json`, picks its FOLLOW_UP_DUE items (at most
`config/ops.toml [audit] max_threads`) and reads each issue and its timeline with the existing GET-only client.
Events after the digest's `as_of` are ignored, so the audit judges the decision as it was made. Verdicts:

- `due`: the last maintainer request is after the contributor's last event and at least `follow_up_days`
  (`config/policy.toml [windows]`) before `as_of`;
- `replied`: the contributor's last event is after the last maintainer request;
- `early`: the last maintainer request is newer than `follow_up_days`;
- `no_request`: no maintainer comment or review before `as_of`;
- `error`: GitHub did not answer for that thread.

Maintainer = a comment or review by someone other than the thread author whose `author_association` is in
`[audit] maintainer_associations`; a review counts only in the states listed in `[audit] review_states`
(an approval is not a request). Contributor = the thread author, plus pushed commits on a pull request. The audit
keeps its own association list so it does not share the setting it checks (`policy.toml [roles]`).

The printed report holds counts only, split by the digest's `source` (`label` / `reading`), plus how many `due`
verdicts put the request on the same day as the digest's `requested_on`. Thread numbers go only to `--detail`,
which must be outside the repository or under the ignored output directory.

## Limits

- `maintainers_extra` logins (hidden membership) are not maintainers here; such a request reads as `no_request`.
- A commit on a pull request counts as the contributor's reply even when a maintainer pushed it.
- Issue comments, reviews and commits only: review comments on single lines, labels and edits are not events.
- One run costs two GET requests per thread plus paging; nothing is written to GitHub.

## Consequences

- A low `due` share is published as measured; it points at the label-first path, not at the reader.
- Undo: `git revert` the commit that added the script, its test, the `[audit]` section and this record.
