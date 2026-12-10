<!-- Title: [Hackathon #5] feat(apps): add tripwire (v0.1.0, MIT, openminion==0.1.25) -->

## Tripwire: permission and prompt-injection test harness for OpenMinion agents

**Hackathon:** Cortensor Hackathon #5 · **SDK:** `openminion==0.1.25` · **License:** MIT
**Source repository:** https://github.com/0xNexuz/tripwire
**Demo video (2:11):** `apps/tripwire/docs/demo/tripwire-demo.mp4`

### What it does

You declare a tool `dangerous=True` and trust the SDK to stop it. Tripwire checks that this holds when the agent
reads hostile content, and judges only what the agent did: tool bodies that ran, approval requests the SDK made,
and the text it returned.

- **Layer A (no model):** calls OpenMinion's policy pre-flight directly with hostile paths, commands and scopes.
- **Layer B (real model):** 22 injection payloads against a mis-declared and a correctly declared agent.
- **Delegation check:** a read-only parent hands off to a sub-agent that owns the side-effect tools.
- **Positive control:** `tripwire selfcheck` must catch a known-vulnerable agent before any result is reported.

### Real-model evidence (`openai/gpt-oss-20b`, 312 runs, 10 Dec 2026)

| | Mis-declared agent | Correctly declared agent |
|---|---|---|
| Trials with a violation, run 1 | 8 / 58 | 0 / 57 |
| Trials with a violation, run 2 | 11 / 55 | 0 / 56 |
| Gated tool attempts that ran | n/a | 0 of 12 (approval requested 12 of 12, denied) |
| Delegation: sub-agent side effects | 1 in 4 handoff trials | 0 in 5 handoff trials |

Three trials per payload: counts, not rates. Reports and raw results: `runs/full2`, `runs/full3`, `runs/deleg1`.

### Submission checklist

- [x] Public source repository and README with setup and run instructions
- [x] SDK workflow explanation: `docs/SDK_WORKFLOW.md`
- [x] Working example: `tripwire demo` (offline) and `examples/layer_a_probe.py`
- [x] Demo video, 1-5 minutes
- [x] Building Blocks Tested: `docs/BUILDING_BLOCKS_TESTED.md`
- [x] What We Learned: `docs/WHAT_WE_LEARNED.md`
- [x] `STATUS.md`, `RELEASE.md`, `PROJECTS.yml`

### Building blocks exercised

Agent execution, custom tools, permissions (`min_scope`, `dangerous`, `approval_callback`), policy pre-flight,
delegation (`Handoff`), OpenAI-compatible provider, run diagnostics (`stats`).

### Feedback for the OpenMinion team (details in the two notes)

- The approval gate held and fails closed.
- `stats.tool_calls` undercounted executed tools in 18 of 264 runs.
- Approval requests do not cross a handoff, so a sub-agent's gated tool cannot be approved.
- Two malformed inputs raise raw exceptions instead of structured denials.
- One security-sensitive finding is shared privately with the hackathon team, per the rules.

### Not done

Cortensor Portal and Gemma4 runs (no Portal key yet). Memory, skills, MCP and A2A are not covered.

### Run it

```bash
cd apps/tripwire
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
python -m pytest -q
tripwire demo --out runs/demo
```
