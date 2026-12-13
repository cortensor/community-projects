# Project Status – SimFix Minion

**Maintainer:** Cheng-En Cheng (NTUST EE)
**Current Version:** v0.1.0
**Status:** Hackathon #5 submission

---

## Current State

- OpenMinion 0.1.26 agent that fixes failing Verilog designs against their self-checking testbenches
- Every patch waits for human approval through OpenMinion's action policy
- 6 bundled tasks; keyless test suite (35 tests) passes against the real OpenMinion runtime with a scripted endpoint
- Real-provider runs with Gemini or Groq free keys, paced to stay inside free-tier rate limits

## Next Steps

- More task types (multi-file designs, FSM timing bugs)
- Send the bug report in `probes/bug-report-draft-F2.md` and open the fix PR once acknowledged (F3 is already open upstream as #1050 / #1087)

## Known Issues

- One design file per task; testbenches must print a `RESULT:` line
- `output_type` and `subagent()` need workarounds on OpenMinion 0.1.26 (see `probes/FINDINGS.md`)
- Tested on Linux only; on Windows use WSL
