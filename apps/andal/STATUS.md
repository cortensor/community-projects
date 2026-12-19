# Status

v0.2.5, submitted to Cortensor Hackathon #5 (final code: tag `submission-4`).

Done:
- gateway with repairs, retries, per-model failover, hedged requests, hash-chained ledger, traces;
- `raw`/`andal` A/B bench and report: pass rate, tokens and seconds per passed task, tool trajectory;
- offline `andal replay` of recorded upstream answers; `andal verify-ledger`;
- `andal fuzz`: 88 malformed outputs, 60/60 repairable ones repaired, 0 unsafe promotions;
- trust gate with hash-chained receipts, pinned validators, deterministic pre-vote checks; live Portal run on 12 adversarial scenarios (`evidence/trust-gate/`);
- retry budget, load-aware hedging, exponential breaker cooldown, shared quota; `andal demo`; GitHub Action and pre-commit hook; `scripts/overnight.py`;
- doctor with `--apply` (writes per-model profiles);
- lint, project-wide, 9 rules tied to upstream issues; field run on 30 other Hackathon #5 projects (27 findings, 22 true; parsed only, never run);
- 118 offline tests; CI replays every committed live trace and verifies every ledger chain against its published anchors;
- Claude Haiku 5.5 control arm run live: 16/21 → 19/21 tasks (`evidence/claude-haiku-control-n3/`);
- two QA passes and an independent review of the fixes, each fix with a test (`evidence/QA.md`);
- circuit breaker, quota guard, re-ask with error, forced-call consensus; `andal top`, `andal otel`;
- upstream: [openminion#1286](https://github.com/openminion/openminion/issues/1286) (closure judge null field): maintainer declined to normalise null in the runtime (fail-closed); we adopted that as `strict` mode and keep the fix PR unopened; [openminion#1287](https://github.com/openminion/openminion/issues/1287): invalid or lowercase `min_scope` crashes the turn after approval (offline repro), confirmed independently by the maintainer (`status:maintainer-investigation`);
- Cortensor Portal feedback: `PORTAL_FEEDBACK.md`.

Next:
- more Portal runs when the network is healthier; each run appends, `andal report` re-derives;
