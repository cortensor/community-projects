# Project Status – docsrun

**Maintainer:** @ToukoUrsin
**Current Version:** v0.1.0
**Status:** Active

## Current state

- Live at https://hk-2418.fly.dev: the recorded review of the OpenMinion 0.1.25 docs, one page per example, and a button that runs any example again on the server (sandbox, rules, agent, fix check).
- Recorded review on docsrun 067d2e0: 167 examples from 36 pages; 78 ran as written, 89 did not. Rules explained 74, the OpenMinion agent investigated 15.
- Fixes proven by re-running them: agent 0 of 4; one-call baseline 0 of 2.
- Verdict category against the author's hand labels: agent 10 of 15, one-call baseline 12 of 15.
- Seven findings about OpenMinion with steps, expected and actual results (FINDINGS.md): offline repros for five, request ids for the Portal one; three were already open upstream and are cited.
- `python -m unittest discover -s tests`: offline unit tests, no model needed.

## Next steps

- Run on each OpenMinion release in CI and diff the verdicts.
- A real container per page instead of a temporary directory, so untrusted docs can be run.
- Record a full review on Cortensor Portal once its turn latency allows it (finding 5).

## Known issues

- The agent's verdicts did not beat one model call on this docs set, and none of its fixes passed; docs-bug verdicts without a passing fix are marked unproven.
- Three of the agent's four proposed fixes were prose instructions, not code, so their re-runs fail on the first word; the baseline's correct fix for `examples/providers/README.md:63` could not reach the model endpoint in its check (a docsrun fault).
- Live runs take one example on its own, so an example that needs an earlier step can fail live and pass in the recorded page run.
- The rules and instructions were written while looking at this same docs set; the numbers are not a held-out test.
