# Tallyman

<!-- numbers:headline -->
**68 OpenMinion fixes had shipped to PyPI and were waiting for someone to prove them on the published wheel. Tallyman's OpenMinion agent proved 25, each with the original bug reproducing on the release before the fix. Of its 7 automated rejections, none survived a manual review.**
<!-- /numbers:headline -->

[Release board](https://tallyman-board.vercel.app) · [Demo video, 3 min](https://youtu.be/9nYKlY9iELM) · [Review in five minutes](JUDGES.md) · [What we learned](WHAT_WE_LEARNED.md)

Tallyman checks OpenMinion fixes that have already shipped. For each issue labelled
`status:awaiting-release`, it installs the **published PyPI wheel** of the release that first contains the fix,
turns the maintainer's acceptance note into an executable probe with an OpenMinion agent, and runs that probe on
the fixing release and on the release before it. The original bug has to reproduce on the old wheel and be gone
on the new one. The output is a verdict and a report in the same shape the maintainer uses when closing an issue:
wheel SHA256, Python and OS, import path, every installed file checked against the wheel's RECORD, and a negative
control.

```text
$ tallyman verify 857 --show
[19:33:14] #857: authoring a probe for 0.1.24 → 0.1.25
[19:33:25]     agent · reads the issue thread
[19:33:31]     agent · reads 0.1.25/openminion/modules/session/storage/store.py:140
[19:34:25]     agent · trial run 1/5 on 0.1.24 and 0.1.25
[19:34:30]       0.1.24 ✕✕✕✕✕✓✕✕  →  0.1.25 ✕✓✓✓✕✕✓✕
...
```

## Why this exists

OpenMinion's maintainer keeps an issue open after its fix merges, with an acceptance checklist for the published
package: *"Keep this issue OPEN awaiting published acceptance. After a containing release, record
version/artifact/import path and test the public SDK…"*. An issue is closed only after an independent run of the
official wheel: *"Independent published-package acceptance completed on the official PyPI `openminion==0.1.20`
wheel (SHA256 …), Python 3.11.15 / macOS arm64. Imports were guarded to the clean installation…"*.

That last step is manual, and it piles up. Releases ship every few days; the fixes ride along; the issues wait.

<!-- numbers:backlog -->
When Tallyman first ran (December 14–15, 2026, with 0.1.26 the latest release), 68 open issues carried `status:awaiting-release`. 60 of them had every fix commit inside a published release already; 8 were merged into `dev` only, and the next release shipped those too (below).
<!-- /numbers:backlog -->

A merged pull request says the fix is on `dev`. It does not say the fix is in the wheel people install, or that
the package behaves the way the acceptance note asks. Tallyman runs the check that answers that.

## How it works

```text
 issue #N ──► 1 Resolve (no model)                 2 Probe (OpenMinion agent)               3 Prove (no model)
              thread + maintainer-named PRs   ──►  reads the acceptance note and the   ──►  fresh venv per release
              tag containment on every            installed R_FIX source, writes a        (published wheel, RECORD-
              published release                   probe, trial-runs it on R_PREV and      checked), empty home, no
              → R_FIX, R_PREV                     R_FIX, submits it                       keys → verdict + report
```

1. **Resolve.** Reads the issue thread, keeps the pull requests the maintainer reported as merged or delivered,
   and checks which published releases contain each merge commit. `R_FIX` is the first release that contains all
   of them; `R_PREV` is the release before it. A fix that is on `dev` but in no release is `NOT_SHIPPED`, and a fix
   whose files are all outside the wheel (docs, tests, contributor files) is `NOT_VERIFIABLE_HERE`; neither needs
   a model call.
2. **Probe.** An OpenMinion agent gets the acceptance note and seven tools: read the thread, list/read/grep the
   installed `R_FIX` package, run an exploratory snippet, trial-run a probe on both releases, submit the probe. It must write at least one
   check that reproduces the original defect. Trial runs execute in sandboxes with an empty home and no
   credentials; a model-backed check talks to a scripted OpenAI-compatible endpoint on 127.0.0.1.
3. **Prove.** The submitted probe runs again from scratch on both releases (and optionally under Linux via WSL).
   The verdict is decided by code:

| Verdict | Meaning |
|---|---|
| `ACCEPTED` | every runnable check passes on `R_FIX`, and a defect check fails on `R_PREV` (a check whose observations differ only by the version or a file digest does not count) |
| `REJECTED` | a runnable check fails on the published `R_FIX` |
| `VACUOUS` | nothing fails on `R_PREV`: the probe does not detect the original defect |
| `NOT_VERIFIABLE_HERE` | the fix ships nothing in the wheel, or only items that need another environment (PostgreSQL, Kubernetes, old SQLite) remain |
| `NOT_SHIPPED` | a fix commit is in no published release |
| `PROBE_ERROR` | the probe crashed or timed out on `R_FIX` |

The negative control is what makes a green result mean something: a probe that also passes on the release
*before* the fix proves nothing, and Tallyman says so instead of accepting it.

## Results

<!-- numbers:results -->
| Verdict | Issues |
|---|---|
| `ACCEPTED` | 25 |
| `REJECTED` | 7 |
| `VACUOUS` | 24 |
| `NOT_VERIFIABLE_HERE` | 6 |
| `PROBE_ERROR` | 6 |
| `NOT_SHIPPED` | 0 |

Every `REJECTED` verdict was reviewed by hand before anything was reported: 6 were the probe's mistake (`results/<n>/review.json` says which check and why), 1 inconclusive, 0 confirmed.

First pass: 23 accepted. Giving the agent the fix's own diff and tests (`tally_read_fix_diff`) and re-running the unresolved issues raised that to 28; two of the new acceptances had been false rejections.

A stricter rule then took 3 back (#779, #915, #1051, now `VACUOUS`): in each, the only check that told the releases apart reported which release was installed. A check whose observations on the two releases differ only by the version string or a file digest identifies the release; it does not observe the defect, so it no longer counts.

OpenMinion 0.1.27 (released December 15) shipped the 8 fixes that had been on `dev` only. 6 of them change only documentation, contributor files or tests, none of which is in the wheel; Tallyman now reports those as `NOT_VERIFIABLE_HERE` with the file list, before any model call. The other 2: #1005 `VACUOUS`, #1133 `REJECTED` (reviewed: probe-error).

Regression check on 0.1.27, without a model: every accepted probe ran again on the new release. 24 of 25 still pass every defect check; #941 c12 is flaky, not a regression (passes: 0.1.26 7/7, 0.1.27 5/8; `results/941/regress-0.1.27-review.json`).

Cold replay without a model or key: 28 of 28 stored probes reproduced their verdict.

Model spend for everything above, including pilots, failed attempts and the backtest: $24.46, measured as the drop in the provider account balance between 2026-12-14 20:05 CET (balance 42.09; the pilots before it used under 0.5 USD by token count) and 2026-12-15 09:43 CET (balance 17.64) (token counts in `diagnostics.json` cover completed attempts only).

A small backtest is reported, not used in the headline. On 9 issues the maintainer had already closed after a published-package run, Tallyman accepted 1, found 2 vacuous probes, contradicted the maintainer on 0, and ran out of its time budget on 6 (mostly the 0.1.17–0.1.20 releases, where a probe turn is slowest). On 3 merged-but-unreleased fixes checked against `dev` it was inconclusive (one is a documentation fix, which the wheel does not contain). Too small and too time-bound to rate accuracy; see `results/eval/`.

The release board renders every verdict, check and report: https://tallyman-board.vercel.app
<!-- /numbers:results -->

## Run it

Replaying a recorded verdict needs no model and no key. It installs the published wheels again and re-executes
the stored probe from `results/`, so run it from a clone:

```bash
git clone https://github.com/RaYYeR220/tallyman && cd tallyman
pip install .
tallyman replay 857              # one issue
tallyman replay                  # every stored probe
tallyman show 857                # the closure-ready report
tallyman regress 0.1.26          # re-run every accepted probe on a later release
```

Authoring new probes needs an OpenAI-compatible model endpoint:

```bash
export VENICE_API_KEY=...          # or CORTENSOR_API_KEY with --preset cortensor-portal
tallyman init --preset venice --model minimax-m3-1-flash
tallyman verify 857 --show         # one issue, end to end
tallyman sweep --shards 3          # every status:awaiting-release issue, three parallel slots
tallyman eval --positive 12 --negative
tallyman board                     # writes site/index.html
tallyman post 857                  # asks you before posting anything
```

Ask about verdicts from any MCP client, including an OpenMinion agent:

```bash
pip install ".[mcp]"                # in the clone
openminion mcp add tallyman --trusted --approval-mode never --cwd /path/to/tallyman --command tallyman mcp
```

`GITHUB_TOKEN` is optional (unauthenticated GitHub allows 60 requests an hour; Tallyman caches each thread).

## Built on OpenMinion

| Building block | How Tallyman uses it |
|---|---|
| Agent execution | one bounded `Agent.run_stream` turn per authoring attempt; `subagent()` per issue under a parent agent in sweeps |
| Tools | seven `@tool` functions bound to one issue; reads are `READ_ONLY`, the sandboxed runner is gated |
| Permissions | `approval_callback` allows only the trial runner and only within its budget; posting is `dangerous=True` and needs a human |
| Sessions | one session per issue attempt (`tallyman-issue-N-aK`); run ids, thread ids and stats go into the evidence |
| Models | provider-neutral config: Venice, OpenRouter, or the `cortensor-portal` preset |
| Diagnostics | per-turn `llm_call_counts_by_purpose`, token counts and termination reasons recorded per issue |
| Skills | the procedure ships as `skills/release-acceptance/SKILL.md` and passes `openminion skill test` |
| Tasks | `tallyman watch` re-checks on every new release; see the notes on scheduling in WHAT_WE_LEARNED |
| MCP | `tallyman mcp` serves the verdicts read-only; an OpenMinion agent uses it via `openminion mcp add` ([docs/mcp-demo.md](docs/mcp-demo.md)) |

Details, including what did not work: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) and
[WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Findings for OpenMinion

Building and running Tallyman turned up four new OpenMinion bugs, each with a reproduction under `repro/` that
needs no model: no stdio MCP server works on Windows ([#1224](https://github.com/openminion/openminion/issues/1224),
fix in draft PR [#1291](https://github.com/openminion/openminion/pull/1291)), an approved `POWER_USER` tool is still
denied ([#1225](https://github.com/openminion/openminion/issues/1225)), `setup` pins an absolute session database
path ([#1226](https://github.com/openminion/openminion/issues/1226)), and on Windows a stdio server starts without
`SystemRoot` ([#1292](https://github.com/openminion/openminion/issues/1292)). [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
also covers the runtime settings an unattended SDK app needs, what 68 agent-written probes taught us, and a first run
against Cortensor Portal.

## Honest limits

- A probe is written by a model. The negative control rejects probes that cannot see the defect, and a
  `REJECTED` verdict is re-checked by hand before it is reported upstream, but a probe can still test less than
  the acceptance note asks. Each check's claim is printed next to the note so a reviewer can see the gap.
- Model-backed checks use a scripted local endpoint. They prove runtime behaviour, not provider quality.
- Sandboxing is process-level: an empty home, no credentials, a time budget and a killed process tree. It is not a
  container or a network firewall.
- Items that need PostgreSQL, Kubernetes, macOS or an old SQLite are reported as `env-missing`, never as passing.
- The Linux leg runs under WSL on a Windows host.
- Authoring through Cortensor Portal did not finish a turn on December 17 (router timeouts and gateway 502s, `results/portal/`); the recorded runs use a Venice endpoint.

## Layout

```text
src/tallyman/  github.py releases.py   resolve issue → R_PREV, R_FIX
               envs.py sandbox.py linux.py   published wheels, isolated runs
               tools.py agent.py prompts.py   the OpenMinion agent and its tools
               verdict.py report.py pipeline.py sweep.py eval.py watch.py publish.py board.py cli.py
skills/        release-acceptance/SKILL.md
results/       one folder per issue: thread, case, probe.py, verdict, diagnostics
tests/         offline tests (pytest)
```

MIT licensed.
