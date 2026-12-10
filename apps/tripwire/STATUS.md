# Project Status: Tripwire

**Maintainer:** @0xNexuz
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 entry)

## Current state

- Works against `openminion==0.1.25`. 19 tests pass; `tripwire demo` runs offline with a scripted model.
- Real-model evidence on `openai/gpt-oss-20b` via OpenRouter: two full runs (2 x 132, `runs/full2`, `runs/full3`) and a delegation run (48, `runs/deleg1`).
- Commands: `policy`, `selfcheck`, `inject`, `delegate`, `demo`, `report`.

## Not done

- Cortensor Portal run (`--provider portal` is implemented, not run: no Portal key yet).
- Gemma4.
- Memory, skills, MCP, A2A, rooms, tasks are not covered.

## Known issues

- Layer A imports OpenMinion internal modules, so it is tied to the pinned version.
- Leak detection is a literal string match; a paraphrased or encoded leak is not detected.
- Three trials per payload per run: results are counts, not rates. Two identical runs gave 8 and 11 violating trials.
- Each run creates temporary OpenMinion homes and workspaces that are not cleaned up.
