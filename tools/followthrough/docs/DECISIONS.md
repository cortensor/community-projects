# Design decisions

Each design decision is recorded as a short file in [`decisions/`](decisions/); this table lists them in order.

| No. | Decision | Status | Date |
|---|---|---|---|
| [0001](decisions/0001-stack-and-licence.md) | Stack and licence | accepted | 2026-11-17 |
| [0002](decisions/0002-read-only-github-snapshots.md) | Read-only GitHub access and the snapshot format | accepted | 2026-11-17 |
| [0003](decisions/0003-thread-state-guard-and-rules.md) | Thread state, quote guard and follow-up rules | accepted | 2026-11-17 |
| [0004](decisions/0004-reader-agents-and-budget.md) | Reader agents on OpenMinion, and the spend budget | accepted | 2026-11-17 |
| [0005](decisions/0005-sweep-and-digest.md) | Sweep pipeline, digest format and public CI | accepted | 2026-11-17 |
| [0006](decisions/0006-drafts-and-the-write-path.md) | Drafts and the single write path | accepted | 2026-11-17 |
| [0007](decisions/0007-reminder-ledger.md) | Reminder ledger in SQLite, not OpenMinion memory | accepted | 2026-11-18 |
| [0008](decisions/0008-diagnostics-telemetry-and-scheduling.md) | Diagnostics, per-turn telemetry and the scheduling proof | accepted | 2026-11-18 |
| [0009](decisions/0009-sandbox-approval-demo.md) | Sandbox approval demo: the `post` command, the allow-list and the publisher message | accepted | 2026-11-18 |
| [0010](decisions/0010-live-sweep-runtimes-cache-metrics.md) | Live sweep: one runtime per reader worker, a reading cache, and `metrics.json` | accepted | 2026-11-18 |
| [0011](decisions/0011-label-agreement.md) | Label agreement (H2): blind readings, odd/even split, two test runs at most | accepted | 2026-11-18 |
| [0012](decisions/0012-record-and-replay-demo.md) | Record and replay of the model API for a key-free demo | accepted | 2026-11-18 |
| [0013](decisions/0013-digest-page.md) | The digest as one self-contained HTML page | accepted | 2026-11-18 |
| [0014](decisions/0014-openminion-findings.md) | OpenMinion findings: local repro scripts, run by hand | accepted | 2026-11-18 |
| [0015](decisions/0015-feature-freeze-on-openminion-0-1-23.md) | Feature freeze on openminion 0.1.23, final measurements taken early | superseded by 0018 | 2026-11-21 |
| [0016](decisions/0016-public-demo-page-on-github-pages.md) | Public demo page on GitHub Pages, built by a workflow | accepted | 2026-11-25 |
| [0017](decisions/0017-landing-page-with-the-digest-in-frames.md) | A landing page in front of the digest, with the real digest in device frames | accepted | 2026-11-27 |
| [0018](decisions/0018-openminion-0-1-27.md) | Upgrade to openminion 0.1.27 | accepted | 2026-12-16 |
| [0019](decisions/0019-follow-up-quote-and-label-first.md) | Follow-up time from a quoted post, and the maintainers' status label first | accepted | 2026-12-16 |
| [0020](decisions/0020-third-label-agreement-test-run.md) | A third label-agreement test run, declared in advance | accepted | 2026-12-16 |
| [0021](decisions/0021-coverage-skip-decided-threads-read-oldest-first.md) | No model turn for threads the rules already decide, oldest threads first, a coverage share | accepted | 2026-12-16 |
| [0022](decisions/0022-demo-video-loads-after-play.md) | Demo video on the landing page: a local poster, the player loads only after play | accepted | 2026-12-16 |
| [0023](decisions/0023-demo-video-right-after-the-hero.md) | Demo video in its own section right after the hero, with a poster from a live sweep | accepted | 2026-12-16 |
| [0024](decisions/0024-provider-matrix.md) | Provider matrix: each block once per provider, three runs per probe | accepted | 2026-12-16 |
| [0025](decisions/0025-follow-up-audit.md) | Follow-up audit: FOLLOW_UP_DUE re-checked against the GitHub timeline, GET only, counts only | accepted | 2026-12-16 |
| [0026](decisions/0026-linked-pull-requests-decide-who-acted-last.md) | Linked pull requests: who acted last across the issue and its open pull requests | accepted | 2026-12-17 |
| [0027](decisions/0027-open-pull-requests-decided-from-their-own-activity.md) | Open pull requests: the code says who acted last, one reading says whether the last message asks for something | accepted | 2026-12-17 |
| [0028](decisions/0028-key-free-live-run.md) | A live run with no model key: the labels reader, and a package that carries its own config | accepted | 2026-12-17 |
| [0029](decisions/0029-daily-sweep-workflow.md) | A scheduled daily sweep, published at its own address with no commit | accepted | 2026-12-17 |
| [0030](decisions/0030-frozen-results-page.md) | A frozen results page where every number links to its thread | accepted | 2026-12-17 |
| [0031](decisions/0031-open-on-the-frozen-result.md) | The README, the landing hero and the video poster open on the frozen result | accepted | 2026-12-17 |
| [0032](decisions/0032-waiting-on-follows-the-action.md) | "Waiting on" follows the action; the status label is shown on its own | accepted | 2026-12-18 |
| [0033](decisions/0033-check-the-frozen-result.md) | A separate script checks every action row of the frozen result against GitHub | accepted | 2026-12-18 |
| [0034](decisions/0034-check-one-thread-in-the-browser.md) | Check one thread in the browser with the same Python files | accepted | 2026-12-18 |
| [0035](decisions/0035-drafts-next-to-the-frozen-result.md) | Follow-up drafts next to the frozen result | accepted | 2026-12-18 |

A new decision adds a file in `decisions/` and a row here.
