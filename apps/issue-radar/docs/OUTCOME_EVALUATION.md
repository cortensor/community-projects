# Outcome evaluation — does the triage decide correctly?

This file exists because "the agent produces a report" is not the same as "the decisions are
right". It compares what Issue Radar decided against a reference written by hand from the same
issue text, and it reports the cases where the pipeline produced no model decision at all.

Two files make it repeatable:

- `examples/reference-decisions.json` — 12 issues, each with a category, severity, area,
  duplicate, needs-info flag and a one-line rationale. Written from the issue text alone, in the
  severity vocabulary the agent is prompted with (P0 data loss/security/silent corruption,
  P1 core flow broken with no workaround, P2 degraded, P3 polish), and committed before the
  comparison below was run.
- `tools/evaluate_recorded_run.py` — prints agreement per field, lists each disagreement with
  both rationales, counts fallbacks separately from decisions, and refuses to score fields a run
  did not produce.

```bash
PYTHONPATH=src python3 tools/evaluate_recorded_run.py var/audit-decisions.json
```

## What was actually run

| Run | Provider / SDK | Issue | Comment |
|---|---|---|---|
| `0423818bc1c7` | Pollinations free tier, `openminion` 0.1.26 | #922 | one model decision, confidence 0.88 |
| `b25d7f02fcb5` | same | #913 | **fallback** — request exceeded the provider's 16,000-character cap |
| `52cf922a49d7` | same | #905 | **fallback** — same cap |
| `6c9a56e6b552` | same, 0.1.22 (2026-12-02) | #922 | the recorded run the demo used, confidence 0.92 |

Nine of the twelve issues were **not attempted**: the free tier allows one reply every 45
seconds and rejects a payload over 16,000 characters, and three issues were enough to establish
both the comparison and the failure mode. That is a coverage limit, not a result — it is stated
here rather than hidden.

## Result

Reference: 12 issues. Compared: 3. Model decisions: 1. Fallbacks: 2.

| Issue | Reference | Agent | Agree? |
|---|---|---|---|
| #922 config: profile `name` ≠ key fails the first run | bug / **P2** / config | bug / **P1** / config (0.88) | category, area, dup, needs-info — **severity differs** |
| #913 audit events not persisted | enhancement / P2 / runtime | *fallback* bug / P3 / other (0.15) | not a judgment — provider cap |
| #905 closure judge fails open | bug / P1 / brain | *fallback* bug / P3 / other (0.15) | not a judgment — provider cap |

**The one real disagreement is severity on #922, and both calls are defensible.** The agent
argued P1 because a valid config cannot run at all; the reference chose P2 because renaming the
profile key is a workaround, and P1 is defined as "no workaround". This is exactly the kind of
call a maintainer makes in a second and a rule cannot, which is why the report prints the
rationale next to the severity instead of the number alone.

**Two of three attempts produced a fallback rather than a decision.** That is the more
important result: on a 16,000-character provider, the four-tool triage payload for a normal
issue body does not fit. The report says so on its face (`source=fallback`, confidence 0.15,
"the model returned no decision"), so a reader is never shown a fallback as an opinion — but it
also means the free tier yields a decided issue only for the shorter ones. This matches the
measured request sizes in `docs/WHAT_WE_LEARNED.md` §7 and is why the demo runs one issue per
turn.

## What this does and does not establish

- **Establishes:** the pipeline stores what the model decided, distinguishes a fallback from a
  decision in the artifact itself, and one real decision was close enough to a human reading to
  differ only on severity. The reference and the comparison are reproducible offline.
- **Does not establish:** accuracy across the snapshot. One comparison is one comparison. No
  duplicate-detection true/false-positive rate, no release-note accuracy figure, and no claim
  that nine untried issues would be decided well.
- **Next step, on a provider without the character cap:** `issue-radar triage --limit 12` against
  the same snapshot, then the same evaluation command. The reference file already covers all 12,
  so that run produces a complete table with no further setup.

## Why the reference was written by hand

The point of a reference is to be independent of the thing being measured. It was written from
the issue bodies in `examples/snapshot.json` before the model decisions were compared, and it is
committed in the repository so a judge can disagree with **it** — each entry carries the reason
for its severity, including the two where a different call is reasonable (#905 could be argued
P0; #907 is P0 rather than P1 because the sandbox is a security boundary).
