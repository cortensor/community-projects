# Fixwatch report

Open `status:awaiting-release` issues in OpenMinion/openminion: **68**. Checks that ran: **53**. Not in the matrix, with a typed reason: **15**.

| Verdict | Issues |
|---|---|
| FIXED | 53 |
| NOT_IN_WHEEL | 7 |
| FIX_NOT_IN_WHEEL | 5 |
| NEEDS_SERVICE | 1 |
| FLAKY_UPSTREAM | 1 |
| NEEDS_MODEL | 1 |

**Fixed in a released wheel but still labelled awaiting-release: 53.**

## Matrix

Each cell is 3 runs: ok = fixed behaviour every time, BUG = bug every time, ~ = runs disagreed, err = check could not run, inst = install failed, blank = not tested.

| Issue | Verdict | First fixed in | 0.1.10 | 0.1.11 | 0.1.12 | 0.1.13 | 0.1.14 | 0.1.15 | 0.1.16 | 0.1.17 | 0.1.18 | 0.1.19 | 0.1.20 | 0.1.21 | 0.1.22 | 0.1.23 | 0.1.24 | 0.1.25 | 0.1.26 | 0.1.27 | dev |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| [#384](https://github.com/OpenMinion/openminion/issues/384) Agent.run returns run_state="completed" when the runtime hit | FIXED | 0.1.12 | BUG | BUG | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| [#474](https://github.com/OpenMinion/openminion/issues/474) @tool handler crashes with TypeError for functions with posi | FIXED | 0.1.25 |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok |
| [#478](https://github.com/OpenMinion/openminion/issues/478) Freshness/grounding guard requires no live evidence for news | FIXED | 0.1.24 |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#483](https://github.com/OpenMinion/openminion/issues/483) segments_to_messages emits 'memory' and 'self_awareness' sys | FIXED | 0.1.24 |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#484](https://github.com/OpenMinion/openminion/issues/484) BlobStoreFS loses content-addressability when identical cont | FIXED | 0.1.24 |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#490](https://github.com/OpenMinion/openminion/issues/490) utility.calculate_expression raises raw Python exceptions fo | FIXED | 0.1.18 |  |  |  |  | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| [#492](https://github.com/OpenMinion/openminion/issues/492) file.find and file.search glob patterns match across path se | FIXED | 0.1.25 |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok |
| [#556](https://github.com/OpenMinion/openminion/issues/556) openminion run --session returns the settled first turn inst | FIXED | 0.1.18 |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| [#557](https://github.com/OpenMinion/openminion/issues/557) Shared Python 3.11 CI failure in execution allowlist tests | FIXED | 0.1.17 |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| [#564](https://github.com/OpenMinion/openminion/issues/564) Migration v14 fails on SQLite < 3.33 (UPDATE ... FROM), bloc | FIXED | 0.1.18 |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| [#602](https://github.com/OpenMinion/openminion/issues/602) brain: truncated or safety-filtered provider responses are r | FIXED | 0.1.23 |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok | ok |
| [#612](https://github.com/OpenMinion/openminion/issues/612) tools: async @tool handlers are never awaited; the tool resu | FIXED | 0.1.25 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok |
| [#639](https://github.com/OpenMinion/openminion/issues/639) trace: recordings cannot be re-executed and failures have no | FIXED | 0.1.24 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#654](https://github.com/OpenMinion/openminion/issues/654) Kubernetes exec can leave a dispatched attempt unfinished wh | FIXED | 0.1.24 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#663](https://github.com/OpenMinion/openminion/issues/663) Reject malformed RPC nonce values during blockchain preparat | FIXED | 0.1.24 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#677](https://github.com/OpenMinion/openminion/issues/677) expired memory records stay retrievable: expires_at is only  | FIXED | 0.1.24 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#678](https://github.com/OpenMinion/openminion/issues/678) destructive-action approval gate is unwired dead code and ha | FIXED | 0.1.21 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | ok | ok | ok | ok | ok | ok | ok | ok |
| [#679](https://github.com/OpenMinion/openminion/issues/679) no-progress counter ends productive turns: two failures of t | FIXED | 0.1.24 |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#707](https://github.com/OpenMinion/openminion/issues/707) cli: `/model setup` asks for a connection number without sho | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#717](https://github.com/OpenMinion/openminion/issues/717) Provider retry ignores Retry-After on 429, so a per-minute r | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | ok | ok | ok | ok | ok |
| [#745](https://github.com/OpenMinion/openminion/issues/745) README `Agent` + `@tool` snippet stops at a policy confirmat | FIXED | 0.1.22 |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok | ok |
| [#751](https://github.com/OpenMinion/openminion/issues/751) cli: `openminion time <subcommand>` fails with tool_not_foun | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | BUG | BUG | ok | ok | ok | ok |
| [#752](https://github.com/OpenMinion/openminion/issues/752) cli: bare `openminion replay` crashes with AttributeError in | FIXED | 0.1.23 |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok | ok | ok |
| [#766](https://github.com/OpenMinion/openminion/issues/766) storage: empty storage.path ("") in agents.json resolves to  | FIXED | 0.1.23 |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok |
| [#767](https://github.com/OpenMinion/openminion/issues/767) cli: add `config diff` so an import can be previewed before  | FIXED | 0.1.23 |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok |
| [#769](https://github.com/OpenMinion/openminion/issues/769) [0.1.22] Runtime bootstrap fails on Windows (WinError 206) b | FIXED | 0.1.23 |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok | ok |
| [#783](https://github.com/OpenMinion/openminion/issues/783) brain: the per-loop read cache keeps serving stale results a | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok | ok |
| [#784](https://github.com/OpenMinion/openminion/issues/784) freshness: a verb-plus-tool-noun message skips classificatio | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok | ok |
| [#790](https://github.com/OpenMinion/openminion/issues/790) tools: the prompt truncates every tool output string at a fi | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#803](https://github.com/OpenMinion/openminion/issues/803) AgentOutputValidationError reports "Invalid JSON" when the r | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#805](https://github.com/OpenMinion/openminion/issues/805) memctl cannot run in the standard layout: it requires a memo | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok |
| [#813](https://github.com/OpenMinion/openminion/issues/813) tool: add file.mkdir and file.copy to the file family | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#821](https://github.com/OpenMinion/openminion/issues/821) fetch URL policy crashes or misclassifies malformed IPv6 URL | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#823](https://github.com/OpenMinion/openminion/issues/823) SSM transport can leave dispatched attempts unfinished or ma | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#824](https://github.com/OpenMinion/openminion/issues/824) memory: purge_soft_deleted compares expires_at as text, dele | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#825](https://github.com/OpenMinion/openminion/issues/825) context: RepoMapCache.refresh drops all subdirectory symbols | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok |
| [#826](https://github.com/OpenMinion/openminion/issues/826) session: diff_session_branches hashes session_id/timestamps  | FIXED | 0.1.24 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok | ok |
| [#827](https://github.com/OpenMinion/openminion/issues/827) import_omx allows out-of-bundle table paths, drops heterogen | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok | ok |
| [#857](https://github.com/OpenMinion/openminion/issues/857) session: SQLiteSessionStore(":memory:").close() leaks tempor | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#868](https://github.com/OpenMinion/openminion/issues/868) Security repair child scope overwrites concurrently committe | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | err | BUG | ok | ok | ok |
| [#874](https://github.com/OpenMinion/openminion/issues/874) gateway: omitting default_channel in agents.json raises Runt | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#891](https://github.com/OpenMinion/openminion/issues/891) cli: add a compact session timeline and /timeline slash | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#905](https://github.com/OpenMinion/openminion/issues/905) brain: fail closed when the closure judge raises | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#907](https://github.com/OpenMinion/openminion/issues/907) runtime: remove Pyodide from the sandbox registry and mark i | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#910](https://github.com/OpenMinion/openminion/issues/910) approvals: persist pending approval requests and add a resta | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#913](https://github.com/OpenMinion/openminion/issues/913) runtime: persist audit events and record kill-switch interve | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#915](https://github.com/OpenMinion/openminion/issues/915) memory: add a manual memctl consolidate command over the exi | FIXED | 0.1.25 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok | ok |
| [#941](https://github.com/OpenMinion/openminion/issues/941) api: Agent.run() has no resume option, so a new Agent on an  | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok |
| [#947](https://github.com/OpenMinion/openminion/issues/947) sessions continue: add --last for the most recent active ses | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok |
| [#950](https://github.com/OpenMinion/openminion/issues/950) memory: re-superseding an already-superseded record raises r | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | BUG | ok | ok | ok |
| [#968](https://github.com/OpenMinion/openminion/issues/968) cli: global --demo flag is ignored by `openminion run` | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok |
| [#973](https://github.com/OpenMinion/openminion/issues/973) Agent shared-runtime Handoff/subagent fails with ToolRuntime | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok |
| [#1029](https://github.com/OpenMinion/openminion/issues/1029) cli(timeline): build_timeline does not project durable appro | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | BUG | ok | ok | ok |

## Not in the matrix, with a typed reason

| Issue | Reason type | Why |
|---|---|---|
| #446 | NEEDS_SERVICE | needs a live PostgreSQL database |
| #526 | FIX_NOT_IN_WHEEL | fix PRs #656 and #728 change only examples/, CHANGELOG.md and tests; the wheel has no examples/, so no installed version |
| #527 | FLAKY_UPSTREAM | race that reproduces in about half of submit_turn + cancel runs; no reliable offline check within budget |
| #709 | NOT_IN_WHEEL | the validator script and its TSV baseline live only in the repo |
| #779 | FIX_NOT_IN_WHEEL | fix PR #781 changes only docs/ and documents both fields as unused, accepted by the maintainer as published in v0.1.23 ( |
| #797 | NEEDS_MODEL | needs a provider that makes a real tool call plus a turn timeout; the package has no fake provider for it |
| #1005 | FIX_NOT_IN_WHEEL | fix PR #1085 changes only docs/runtime-surfaces.md, tests and CHANGELOG.md; empty include list publishing every eligible |
| #1051 | NOT_IN_WHEEL | about the repo checkout and its test setup, not the installed package |
| #1052 | NOT_IN_WHEEL | about the repo checkout and its test setup, not the installed package |
| #1054 | FIX_NOT_IN_WHEEL | fix PR #1079 documents SDK runtime ownership and daemon lifecycle and adds tests; no src change, so no installed version |
| #1107 | NOT_IN_WHEEL | about the repo checkout and its test setup, not the installed package |
| #1109 | NOT_IN_WHEEL | the doc file is not in the wheel and the issue says the CLI behaviour is intended |
| #1111 | NOT_IN_WHEEL | the doc file is not in the wheel and the issue says the CLI behaviour is intended |
| #1113 | NOT_IN_WHEEL | the doc file is not in the wheel and the issue says the CLI behaviour is intended |
| #1133 | FIX_NOT_IN_WHEEL | fix PR #1156 changes only CHANGELOG.md and docs/getting-started.md; the maintainer kept default session_id=1 on purpose, |

## Evidence

Every cell's exit codes, durations, output tails and output hashes are in `results/golden/<issue>.json`, with the check script's hash. Stored cells are reused, so to re-run one, delete `results/golden/<issue>.json` and run `uv run fixwatch matrix --source golden --issue N --versions X`.

Host: Linux-7.0.0-1020-azure-x86_64-with-glibc2.43, checks run on Python 3.12 (uv).
