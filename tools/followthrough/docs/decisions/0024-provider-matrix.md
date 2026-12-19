# 0024. Provider matrix: each block once per provider, three runs per probe

Date: 2026-12-16 · Status: accepted

## Context

BUILDING_BLOCKS.md says what each OpenMinion block did for us, but not on which provider. A reader cannot tell
whether a row holds for the key-free `echo` provider, for the `anthropic` adapter, or only for the live model.

## Decision

`scripts/provider_matrix.py` runs one probe per block (typed tool arguments, dangerous tool with approval,
freshness classifier, typed output, closure judge) against `echo`, the `anthropic` adapter pointed at a scripted
local endpoint, and, with `--live`, the real API. The provider list, the row names, the turn timeout and the number
of runs live in `config/ops.toml [matrix]`. Each probe runs 3 times, interleaved, and the cell says how many passed.
The report is written to `docs/provider-matrix.json`; BUILDING_BLOCKS.md holds the table printed from it, and a
test checks that the two match. A provider that was not run reads "not tested". Live spend is booked in the budget
ledger like any other run.

## Consequences

- The first live pass ran each probe once and two probes failed; the second pass ran each three times and both
  passed 3 of 3. One run per cell would have published either result as the answer. Both passes are kept in
  BUILDING_BLOCKS.md.
- The scripted column proves the adapter and runtime path only; it says nothing about how a model behaves.
- The Cortensor Portal has no column until we have access.
- Undo: delete the script, the `[matrix]` section, the JSON report and the BUILDING_BLOCKS section.
