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

**Fix shipped in a released wheel, issue still open under awaiting-release: 53.** The label is often kept on purpose until the maintainer's acceptance checklist is done, so this does not mean the label is stale. ACCEPTANCE.md shows which threads already have a published-package verification.

## Matrix

Each cell is 3 runs: ok = fixed behaviour every time, BUG = bug every time, ~ = runs disagreed, err = check could not run, n/a = the code under test is not in this release yet, inst = install failed, blank = not tested.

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
| [#868](https://github.com/OpenMinion/openminion/issues/868) Security repair child scope overwrites concurrently committe | FIXED | 0.1.26 |  |  |  |  |  |  |  |  |  |  |  |  |  |  | n/a | BUG | ok | ok | ok |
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

## Wheels tested

The `py3-none-any` wheel PyPI serves for each release in the matrix (`data/wheels.json`, from `fixwatch wheels`).

| Version | Wheel | SHA256 | Uploaded (UTC) |
|---|---|---|---|
| 0.1.10 | openminion-0.1.10-py3-none-any.whl | `c8f093890f17` | 2026-10-23 06:59 |
| 0.1.11 | openminion-0.1.11-py3-none-any.whl | `90bbe2bc1fe0` | 2026-10-24 11:07 |
| 0.1.12 | openminion-0.1.12-py3-none-any.whl | `0d9c241e8575` | 2026-10-26 09:37 |
| 0.1.13 | openminion-0.1.13-py3-none-any.whl | `266033a0a438` | 2026-10-27 04:20 |
| 0.1.14 | openminion-0.1.14-py3-none-any.whl | `efd06138b2f1` | 2026-10-28 08:42 |
| 0.1.15 | openminion-0.1.15-py3-none-any.whl | `133e403668f2` | 2026-10-29 03:52 |
| 0.1.16 | openminion-0.1.16-py3-none-any.whl | `d320ede956aa` | 2026-10-30 04:38 |
| 0.1.17 | openminion-0.1.17-py3-none-any.whl | `84e50edf3904` | 2026-11-02 07:08 |
| 0.1.18 | openminion-0.1.18-py3-none-any.whl | `3b13cba5ef9d` | 2026-11-04 16:42 |
| 0.1.19 | openminion-0.1.19-py3-none-any.whl | `186d310f1ef7` | 2026-11-06 16:00 |
| 0.1.20 | openminion-0.1.20-py3-none-any.whl | `afde81e7b3ed` | 2026-11-10 11:07 |
| 0.1.21 | openminion-0.1.21-py3-none-any.whl | `6e444c362dbf` | 2026-11-13 12:59 |
| 0.1.22 | openminion-0.1.22-py3-none-any.whl | `5f3ec671b74f` | 2026-11-15 16:19 |
| 0.1.23 | openminion-0.1.23-py3-none-any.whl | `04e5e0a8af96` | 2026-11-17 12:40 |
| 0.1.24 | openminion-0.1.24-py3-none-any.whl | `d93caac70fa0` | 2026-11-21 14:43 |
| 0.1.25 | openminion-0.1.25-py3-none-any.whl | `f3afb96cb733` | 2026-12-03 04:48 |
| 0.1.26 | openminion-0.1.26-py3-none-any.whl | `5979610bb703` | 2026-12-10 11:57 |
| 0.1.27 | openminion-0.1.27-py3-none-any.whl | `801da1b7e78a` | 2026-12-15 09:23 |

<details><summary>Full SHA256 (sha256sum format)</summary>

```
c8f093890f1715d20af5a674d6c5d925438492cca40f87a98a26e5140a154a09  openminion-0.1.10-py3-none-any.whl
90bbe2bc1fe0f57bc74dbe478c96411006ccc2429295e12fe0b05fd79db6e29b  openminion-0.1.11-py3-none-any.whl
0d9c241e8575a42d54169d50a3db112c23f9980737a593d914ce30090ca74812  openminion-0.1.12-py3-none-any.whl
266033a0a438b2fccc64b5ffec7a7929789108a4962347d6d57dfeb1cfd55897  openminion-0.1.13-py3-none-any.whl
efd06138b2f10da019954539f5e33749aea4cd81727436d659efe0821345f3c4  openminion-0.1.14-py3-none-any.whl
133e403668f24219b66ea1789902229d225e3570fae4c5ede3644746b1594e47  openminion-0.1.15-py3-none-any.whl
d320ede956aa85f13949d157494ad822ca4ac5f0744f763099d589e9f1b8e2ca  openminion-0.1.16-py3-none-any.whl
84e50edf39044917df8f15d9ffb432af97a95ba5c6a88d5af60004a87bc9df2c  openminion-0.1.17-py3-none-any.whl
3b13cba5ef9dc196c5a83126cbeed58c900367f99234478c78ef6d3577814169  openminion-0.1.18-py3-none-any.whl
186d310f1ef753b058dd6e48dfc1282bcbea0e52ba7c78314f063fafc8b27436  openminion-0.1.19-py3-none-any.whl
afde81e7b3ed086b897b6a5a2850c9d274213f8444cf0a5edeb0f261cfa21e19  openminion-0.1.20-py3-none-any.whl
6e444c362dbf880e865f278b38370a915297c457cabc145ebdc233ab93aa4833  openminion-0.1.21-py3-none-any.whl
5f3ec671b74febf07818350aadcd4bfbf4c54d0706fcbfba6572605781683f4b  openminion-0.1.22-py3-none-any.whl
04e5e0a8af9645b74fac1b74adb680508ce3de367739f23eac4ffa220d53affa  openminion-0.1.23-py3-none-any.whl
d93caac70fa0daed97bc32362dd9769ef607a5c75ab34e9c240dc59ce016c2ff  openminion-0.1.24-py3-none-any.whl
f3afb96cb733505a3a85a8ca1c4bdecf283fd9b33d91e6c21a02fed1ddea21ce  openminion-0.1.25-py3-none-any.whl
5979610bb7039f402bfa4342901661c106db22bb54736da506723ff53e168d5d  openminion-0.1.26-py3-none-any.whl
801da1b7e78a13567b96212af613e6bae7441a049cee6b501a29601c1dffc1d2  openminion-0.1.27-py3-none-any.whl
```

</details>

## Evidence

Every cell's exit codes, durations, output tails and output hashes are in `results/golden/<issue>.json`, with the check script's hash. Stored cells are reused, so to re-run one, delete `results/golden/<issue>.json` and run `uv run fixwatch matrix --source golden --issue N --versions X`.

Host: Linux-7.0.0-1020-azure-x86_64-with-glibc2.43, checks run on Python 3.12 (uv).
