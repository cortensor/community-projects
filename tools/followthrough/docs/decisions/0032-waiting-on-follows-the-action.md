# 0032. "Waiting on" follows the action; the status label is shown on its own

Date: 2026-12-18 · Status: accepted

## Context

Each line of the digest and of the results pages carries a "Waiting on" chip. It came from `waiting_on` as the reader
or the maintainers' status label gave it, not from the action the rules chose. When pull request activity decided a
line (ADR 0026), the two could disagree: in the frozen result of 17 December 2026 (UTC), 16 of the 50 lines with an
action showed a party that contradicted the action or showed none. A follow-up due on the contributor could read
"Waiting on: maintainer", and a reply owed by a maintainer on a thread still labelled `status:contributor-in-progress`
read "Waiting on: contributor". A reader checking the page against GitHub sees a wrong party on a third of the lines.

## Decision

- `config/policy.toml [waiting_by_action]` names who has to act next for each action: FOLLOW_UP_DUE and
  TAKEOVER_ALLOWED wait on the contributor, MAINTAINER_REPLY_PENDING on a maintainer, READY_TO_VERIFY on a release.
  `digest.waiting_for` reads that map; actions not in it (NO_ACTION) keep what the reading or label said.
- The digest and `results.document` both apply it, so a digest written before this rule gives the same page as a
  new one. The JSON field keeps its name, `waiting_on`.
- The status label stays visible as its own chip, "Label: <label>" (locale key `results.label_chip`), so a reader
  can still see where the label and the action differ.
- The frozen result `docs/results/openminion-2026-12-17.json` is rebuilt with `scripts/results_data.py` from the
  same 17 December (UTC) 18:33 sweep and snapshot. No new sweep and no model run: only `waiting_on` changes, on those
  16 lines; every count stays the same.

## Consequences

- `tests/test_waiting_on.py` checks each action, the two label-conflict shapes and every action line of the frozen
  result. It fails on the code before this change.
- Another repository with other meanings edits the map, not the code.
- Undo: delete `[waiting_by_action]` entries; lines then show the reading's or label's party as before.
