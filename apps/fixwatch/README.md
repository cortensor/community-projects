# Fixwatch

"Is this bug fixed in the version I can install?" Fixwatch answers that for any PyPI package by running a check on every release. Agents built on the OpenMinion SDK can write the check from a GitHub issue, and plain code refuses a check that doesn't prove the bug.

```
GitHub issue -> bug spec (typed agent, every quote looked up in the issue)
  -> writer agent (tests its script, asks you before each run) -> reviewer subagent (can only veto)
  -> plain-code gate -> the check runs on every release
  -> ask: "I use 8.3.0, does this bug hit me?" (answer compared with the stored scan)
```

Try it without a model or a key. You need [uv](https://docs.astral.sh/uv/), but no clone:

```
curl -O https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/examples/click/3071.py
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch scan click 3071.py --since 8.2.0
```

(In Windows PowerShell write `curl.exe`.) It prints one line per release and ends with `click: broke in 8.3.0, fixed in 8.3.1; bug seen on 8.3.0`.

| Package | Bug reported by a user | Releases run | Broke in | Fixed in |
|---|---|---|---|---|
| click | [#3071](https://github.com/pallets/click/issues/3071): a flag's `default=True` is ignored | 13 | 8.3.0 | 8.3.1 |
| Markdown | [#1694](https://github.com/Python-Markdown/markdown/issues/1694): text after an unclosed `***` disappears | 13 | 3.11.1 | 3.11.4 |
| Markdown | [#1712](https://github.com/Python-Markdown/markdown/issues/1712): a bare `data-toc-label` crashes the toc extension | 13 | 3.11.3 | 3.11.4 |
| marshmallow | [#2915](https://github.com/marshmallow-code/marshmallow/issues/2915): `Constant(required=True)` raises ValueError | 33 | 4.2.2 | 4.2.3 |

These four scripts are hand-written. They are in [`examples/`](examples), with the stored runs in `examples/results/`.

**In short** (Cortensor Hackathon #5, OpenMinion SDK 0.1.27):

- **OpenMinion's own backlog:** 68 issues were open as `status:awaiting-release` on 2026-12-15. 53 can be checked from a wheel, and all 53 accepted fixes already ship in one. [Results](#results-on-openminion)
- **SDK bugs:** 37 probes cover the 10 building blocks on every wheel from 0.1.10. We filed three bugs and the maintainer confirmed all three: [#1258](https://github.com/openminion/openminion/issues/1258), [#1259](https://github.com/openminion/openminion/issues/1259) and [#1284](https://github.com/openminion/openminion/issues/1284). A fix for #1284 is open as [PR #1297](https://github.com/openminion/openminion/pull/1297). [Findings](#what-works-and-what-is-broken-in-the-sdk)
- **Runs on Cortensor's network:** `fixwatch ask --issue 384` ran through the Cortensor Portal on `oss-20b`, and 4 of 6 recorded runs were accepted. [Portal](#on-the-cortensor-portal)
- **Links:** [demo video (3:03)](https://youtu.be/zYlQN0CZZmk) · [DoraHacks BUIDL](https://dorahacks.io/build/55414) · live dashboard https://dakshhhhh-ops.github.io/fixwatch/ · submission PR [cortensor/community-projects#210](https://github.com/cortensor/community-projects/pull/210)

## Use it on any PyPI package

**With your own script, no model.** The script imports the package, prints `BUG: ...` and exits 1 when the bug shows, or prints `FIXED: ...` and exits 0. Anything else counts as "no answer", and the last line of the output names those releases.

```
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch scan Markdown check.py --module markdown --since 3.8
```

Each release gets its own venv. uv refuses a file whose sha256 is not one PyPI lists for that release, and dependencies resolve as of two days after the newest release. Every release is run, so a bug that was fixed and came back shows up. Without `--since` it runs the newest 30 final releases.

**From a GitHub issue, with the agents.** This needs a model profile ([setup](#model-setup-local-ollama)).

```
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch issue marshmallow https://github.com/marshmallow-code/marshmallow/issues/2915 --since 3.20.0
```

1. **Bug spec.** An agent with typed output says what triggers the bug, what happens and what should happen. Each needs an exact quote, and plain code looks the quotes up in the issue. If they don't hold up twice, the issue text is used alone.
2. **Writer.** An agent reads the issue through a READ_ONLY tool and tests its script through `try_check`, a `dangerous=True` tool that asks you before each run. It gets up to 2 more turns when the script isn't accepted.
3. **Reviewer.** A subagent with no tools compares the script with the issue, because a script can prove a real bug that isn't the reported one. It must quote both. It can only veto, and a script it gave no usable answer on is not accepted.
4. **Gate.** Plain code wants BUG on the reported release, FIXED on a newer one, and BUG again when the old release carries the newer version number. The reviewer can't rescue a script the gate refuses.

Only an accepted script is run on every release.

**How good is the reviewer?** On OpenAI `gpt-4.1-mini`, with 12 scripts labelled before the first run and one run each, it vetoed 6 of 6 wrong scripts. Of 6 good ones it approved 3, vetoed none and gave no usable answer on 3. We then fixed how its answers are checked, and those 3 were approved. That fix was made after seeing this set and the wrong scripts were not run again, so it is not a fresh test. The bug spec's quotes held up on 3 of the 4 issues. Both were measured on their own: there is no full recorded `fixwatch issue` run with them yet. Every run is in [`measure/reviews.jsonl`](measure/reviews.jsonl).

**How good is the writer?** Before the bug spec and the reviewer existed, the gate accepted 2 of its 4 scripts on `gpt-4.1-mini` (#1712 and #2915), and both agreed with the hand-written check on every release. It refused the #1694 script, which looked for the wrong text, and the #3071 scripts, which never showed the bug. #2915 took four runs while we fixed the agent, and in one of them the model tested a bug it had made up. The last record per issue is in `examples/agent/`.

**Ask about a saved scan.** The agent looks the release up with one READ_ONLY tool and reports the row it gets back. The row is worked out in code, so the agent does not reason about the scan. Plain code then compares the reply with the stored scan, rejects it if the agent looked up another release or none, and prints what the scan says. A release nobody ran comes back as "not tested". `--then` asks about another release on the same thread. From a clone:

```
uv run fixwatch ask --package click --issue 3071 --version 8.3.0 --then 8.3.1
```

**Why the row comes from code.** The first version gave the agent the whole scan. On `gpt-4.1-mini`, over the four example scans:

| The release asked about | Accepted |
|---|---|
| was scanned (4 with the bug, 4 without) | 8 of 8, after one earlier run where the SDK dropped the answer |
| was not scanned | 0 of 8: the model said "not affected" 5 times, and "not tested" with a wrong release to move to 3 times |

Plain code rejected all 8 wrong answers. These totals include 10 follow-up questions: 4 of 4 accepted on scanned releases, 0 of 6 on the others. All 17 answers are in [`measure/ask-openai/ask.jsonl`](measure/ask-openai/ask.jsonl). The lookup version passes its offline tests, but has no recorded answer from a real model yet. On the Cortensor Portal, `ask --package` has no accepted answer so far, because `oss-20b` did not reply in time.

**In CI.** The scan is also a GitHub Action. With `fail-on-bug` the job fails while the newest release still has the bug.

```yaml
- uses: actions/checkout@v4
- uses: Dakshhhhh-ops/fixwatch@main
  with:
    package: click
    check: checks/flag_default.py
    since: 8.2.0
    fail-on-bug: true
```

[`any-package.yml`](.github/workflows/any-package.yml) runs the four examples this way on Linux, Windows and macOS and compares every release with the stored run.

Limits: final releases only, Python 3.12, and the package must install there. The agents can't prove a bug that is still open in the newest release, because there is no fixed release to test against; use `scan` for those. `fetch`, `triage` and `checklist` are for OpenMinion only.

**The approval prompt is not a sandbox.** Scripts come from public issue text and run with full network and filesystem access as your user, although they see no tokens. Read them first. Run untrusted batches, and anything with `--auto-approve`, in a VM or a container.

## On the Cortensor Portal

On 19 December `fixwatch ask --issue 384` ran on Cortensor's network (`oss-20b`). In the run shown in the demo video the agent made 4 model calls in 461.5 s, called its tool and answered, and plain code ACCEPTED the answer. 4 of 6 recorded runs were accepted.

At first no agent turn could finish there:

- long prompts are cut without an error;
- a typed answer sent as text comes back as a 502;
- the SDK never sends a failed Portal call again;
- the SDK drops its session after 60 s, while Portal calls took up to 290 s.

[`portal/README.md`](portal/README.md) has the steps to repeat it, the failed runs and every reply. `portal/relay.py` there works for any OpenMinion app. The extractor, reviewer, triage and digest results in this README come from `gpt-4.1-mini` or local `qwen3:8b`, not from the Portal.

## Results on OpenMinion

OpenMinion is Cortensor's agent stack, and builders install it from PyPI. It labels an issue `status:awaiting-release` when the fix is merged to `dev`, and keeps it open until the fix is accepted from a published package. The label doesn't say if the wheel you have contains the fix. Fixwatch does.

Linux CI run [50109072892](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50109072892) ran 53 hand-written checks 3 times on every release from the reported version to 0.1.27, plus `dev` fb0095b. All 1,179 runs on released wheels used a wheel whose sha256 matches PyPI.

| Verdict | Issues |
|---|---|
| FIXED in a released wheel, still labelled | 53 |
| STILL_REPRODUCES, FLAKY or INCONCLUSIVE | 0 |
| Not checkable from a wheel, typed reason | 15 |

- 41 of the 53 fixes first ship in 0.1.24 to 0.1.26, and none needed 0.1.27. 53 of 53 is the expected shape, since the label is applied at merge. What is new is which wheel each fix arrived in, with a BUG control on an older one. [ACCEPTANCE.md](ACCEPTANCE.md) has one row per issue.
- For 36 of the 53, the thread had no published-package verification yet and no other reason to stay open.
- **FIXED is not "ready to close".** It says the accepted fix's code path behaves on that wheel. The threads ask for 372 more items: the checks cover 35, cover 126 in part, miss 200, and 11 are held. No issue is fully covered. [CHECKLIST_MAP.md](CHECKLIST_MAP.md) lists them, as the maintainer asked on [#1217](https://github.com/openminion/openminion/issues/1217). Closing stays their decision.
- The maintainer inspected the revised #827 check, its CI log and its artifact, and [accepted that bounded evidence](https://github.com/openminion/openminion/issues/1217#issuecomment-7830700148): that one check, not the other 52, and not closure.
- Sometimes the accepted fix is narrower than the title. The #478 title bug still reproduces on 0.1.27 and `dev`. [STILL_REPRODUCES.md](STILL_REPRODUCES.md) explains these cases.

**The full run was reproduced.** On 18 December, CI run [50348097686](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50348097686) started from empty environments and gave the same outcome in all 446 issue-check cells and all 703 probe cells. It took 54 minutes.

Full matrix: [REPORT_GOLDEN.md](REPORT_GOLDEN.md). Raw runs: `results/golden/<issue>.json`.

## What works and what is broken in the SDK

Each of the 37 probes tests one behaviour on every wheel from 0.1.10 to 0.1.27 plus `dev`, with a scripted offline provider. 33 pass on 0.1.27 and none regressed. The other four:

| Broken | Releases | Upstream |
|---|---|---|
| `subagent()` loses its parent's agent profile | all, and `dev` | [#949](https://github.com/openminion/openminion/issues/949) |
| `capability_report()` marks the provider serving turns as disabled | all, and `dev` | [#1258](https://github.com/openminion/openminion/issues/1258), ours, confirmed |
| A public `ProviderError` loses its code and is retried 9 times | all, and `dev` | [#1259](https://github.com/openminion/openminion/issues/1259), ours, confirmed |
| HTTP 413 "request too large" is retried 9 times | 0.1.18 to `dev` | [#1074](https://github.com/openminion/openminion/issues/1074) |

A third bug of ours, found by hand, is also confirmed: `file.search` skips files over 200,000 bytes and reports no match ([#1284](https://github.com/openminion/openminion/issues/1284)). The fix is open as [PR #1297](https://github.com/openminion/openminion/pull/1297), not reviewed yet. We posted tested fix proposals for #1258 and #1259 too, and the maintainer has both on hold. We also added evidence to [#725](https://github.com/openminion/openminion/issues/725) and [#1080](https://github.com/openminion/openminion/issues/1080).

Read more: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) (per block, with workarounds), [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md) (per release), [BUG_REPORTS.md](BUG_REPORTS.md) and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Run it from a clone

You need uv and git, no key and no model. The commands work in PowerShell and in a Linux or macOS shell.

```
git clone https://github.com/Dakshhhhh-ops/fixwatch
cd fixwatch
uv run --extra test pytest -q tests     # offline; plain `uv run pytest` fails, pytest is an optional extra
uv run fixwatch verify                  # 2 to 3 minutes on a cold cache
uv run fixwatch triage --replay         # a few seconds
uv run fixwatch gate tests/cheats/version_only.py --version 0.1.25
```

- `verify` re-runs one issue's check on the last wheel with the bug, the first with the fix, and the newest. It compares answers and wheel hashes with the committed result and ends with `VERIFIED` or `MISMATCH`. The default is #612; `--issue N` takes any of the 53.
- `triage --replay` puts every saved agent run through the live checks again, and checks that the opposite decision is rejected. It calls no model.
- `gate` shows the accept rule refusing a fake check. It asks before it runs the script.

Other commands:

| Command (`uv run fixwatch ...`) | What it does |
|---|---|
| `matrix --source golden` | The full run: 50 minutes on Linux CI, several hours on Windows. It resumes if stopped. Flags: `--issue N`, `--versions 0.1.26,dev`, `--repeats 1`, `--refresh-dev` |
| `matrix --source blocks` | The SDK probes. `--issue` takes a probe name |
| `report --source golden` | Rebuilds `REPORT_GOLDEN.md` and `ACCEPTANCE.md`. Results whose script has changed are left out, with a warning |
| `fetch` | Reads the issues and fix PRs again (needs `gh`). The counts above then stop matching |
| `summarize` | An agent drafts a maintainer digest, and plain code checks every issue, version and PR number in it. The last run was accepted: 36 issues, 9 LLM calls, 21 minutes on `qwen3:8b`, with `--auto-approve` |
| `checklist`, `site`, `wheels`, `doctor` | Write `CHECKLIST_MAP.md`, the dashboard, the PyPI wheel hashes, and `openminion doctor` for all 22 cached venvs |

**Pinned:** OpenMinion wheels by sha256 (`data/wheels.json`), their dependencies by date and `dev` by commit (`data/pins.json`), Fixwatch itself by `uv.lock`. **Not pinned:** the Python 3.12 patch release, the operating system, and what a live model answers.

## How it works

**Check contract.** Exit 1 with a line starting `BUG:` means the bug is there. Exit 0 with a line starting `FIXED:` means the fix is there. Anything else (a crash, a timeout after 300 s, no marker) means "could not run". A Python crash also exits 1, which is why the marker is required.

**Isolation.** Each version has its own cached uv venv (`~/.cache/fixwatch/venvs`, or `FIXWATCH_CACHE`). Each run gets a fresh temporary home, `python -I` and an allowlisted environment with no tokens. The runner downloads a wheel, checks its sha256 against PyPI, installs that file and records the hash with every run. A mismatch is an install error, never evidence.

**Reported version.** The newest release uploaded before the issue was opened, not what the reporter had installed. The check must give BUG there. The one exception is #868, whose code arrived after its reported 0.1.24, so its control is the BUG on 0.1.25.

**Accepted fix.** A check tests the fix the label tracks, read from the fix PR and the maintainer's last scope comment, not always the bug in the title.

**Verdicts** (`fixwatch/verdict.py`, 3 runs per cell):

| Verdict | Meaning |
|---|---|
| `FIXED` | The latest wheel shows the fix. `<=X` means the bug never showed on a tested version. `>A,<=B` means the releases between A and B could not run |
| `REGRESSED_THEN_FIXED` | Fixed, broken again, and fixed on the latest wheel |
| `FIXED_IN_WHEEL_REGRESSED_ON_DEV` | The latest wheel is fixed, `dev` shows the bug again |
| `STILL_REPRODUCES` | The bug is on the latest wheel, and `dev` does not show the fix |
| `FIXED_ON_DEV_NOT_IN_WHEEL` | Fixed on `dev`, not shipped yet |
| `FLAKY`, `INCONCLUSIVE` | The 3 runs on the latest wheel disagreed, or the check could not run there |

**Checks.** The 53 golden checks are in `checks/`, with a confidence level and gaps for each in [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md). The 15 issues without one have a typed reason in `data/golden_skips.json`: the bug is not in the wheel (7), the fix is docs, examples or tests only (5), or it needs a database (1), a real model (1) or a race that shows about half the time (1). 23 more checks in `checks_closed/` guard closed bugs: 21 still hold, #605 needs a rerun and #606 has not been run ([findings](checks_closed/FINDINGS.md)).

## The extractor, for OpenMinion issues

`fixwatch extract` is the writer and the gate from above, pointed at OpenMinion's backlog. It also reads the fix PRs and the maintainer's last comment through a READ_ONLY tool, `read_fix`. It has no bug spec or reviewer. What the model says about its own script is never used: only recorded runs count.

The relabelling step is there because a script that only compares version numbers would pass otherwise. Fixwatch copies the old wheel's venv and changes its folder name, metadata and `__version__`. An honest check still says BUG there. The gate can still be fooled by a script that looks for a new function name, reads the package's source, or hashes files to spot the copy. Comparing with the hand-written checks (`fixwatch agree`) and a human reader are the defence against that.

### Extractor result so far

On `gpt-4.1-mini` (2026-12-17) it proved 3 of 5 issues. Proved means the matrix gives BUG on the reported wheel and FIXED from the fix onward, the same as the hand-written check.

| Issue | Result | LLM calls | Input / output tokens | Cost | Time |
|---|---|---|---|---|---|
| #752 | proved, fixed in 0.1.23 | 6 | 27,030 / 1,426 | $0.011 | 47 s |
| #857 | proved, fixed in 0.1.25 | 6 | 21,146 / 1,411 | $0.010 | 46 s |
| #950 | proved after 2 feedback turns, fixed in 0.1.26 | 14 | 56,246 / 4,008 | $0.027 | 109 s |
| #766 | not counted: right on Linux, fails on Windows, and the current gate refuses it there | 7 | 31,818 / 1,911 | $0.014 | 82 s |
| #474 | no script: the SDK answered with a canned reply before any tool call | 2 | 4,615 / 724 | $0.003 | 50 s |

With a smoke test and failed attempts, that day took 41 LLM calls, 162,807 input tokens (29,184 cached) and 12,001 output tokens, $0.076 in total on our own OpenAI key. Free Groq refused every request, because OpenMinion's first one (about 9.2k tokens) is over its 8,000 tokens-per-minute cap.

Local `qwen3:8b` on a 6 GB GPU proved 0 of 6: its scripts crashed on names the model invented, and the gate accepted none. Logs: `data/extract_log.ollama.json`. The committed agent results come from Linux, so [AGREEMENT.md](AGREEMENT.md) shows 4 of 4. More detail is in [STATUS.md](STATUS.md).

### Model setup (local Ollama)

```
ollama pull qwen3:8b
ollama create qwen3-8b-12k -f ollama/Modelfile
uv run openminion setup --provider ollama --model qwen3-8b-12k --no-chat
```

`setup` writes to `~/.openminion`. To leave an existing setup alone, set `OPENMINION_HOME` to a new folder first. Then edit the `agents.json` it wrote:

| Setting | Value | Why |
|---|---|---|
| `provider_config_overrides.timeout_seconds` | `600` | the default is 60 s (openminion#898) |
| `brain_turn_timeout_seconds` | `1200` | `Agent.run(timeout_seconds=...)` does not extend it (openminion#770) |
| `providers.ollama.tool_call_strategy` | `"hybrid"` | the default hides the tools' argument schemas from the model |
| `runtime.memory_enabled` | `false` | otherwise notes from one issue show up in the next one's prompt |
| `providers.ollama.model`, and `ollama` under `agents.openminion.model_connections` | `qwen3-8b-12k` | Ollama's default context silently cuts long prompts (openminion#725) |

Then run `fetch` once (or have `gh` logged in), and:

```
uv run fixwatch extract --issue 474
uv run fixwatch matrix --source agent --issue 474   # only if extract printed READY
uv run fixwatch agree
```

## Triage: can this issue close?

`fixwatch triage --issue N` puts most of the SDK in one run, and plain code checks every step:

1. A lead agent reads the result and the checklist, and passes them through a `Handoff` to an auditor with typed output.
2. On the same thread, under the [closure-policy](skills/closure-policy/SKILL.md) skill, the lead answers KEEP_OPEN or CAN_CLOSE.
3. It writes a note with `memory.write` and a weekly reminder with `task.schedule`. Both are refused unless they match the stored facts. `--recall` finds the note from a new session.

On `gpt-4.1-mini`, 8 of 9 runs were accepted: 3 of 3 on #384, 3 of 3 on #474 and 2 of 3 on #478. In the ninth the auditor reworded a field it had to copy. The note was recalled in all 9. An accepted run took 27 or 28 LLM calls, 82 to 101 s and about $0.03.

**You don't need a model for this decision.** Every checked issue still has open items, so the answer is always KEEP_OPEN and plain code knows it. That makes triage a fair test of the SDK. It did need the gate: in one development run the model wanted to close #384 with five items open.

Limits: CAN_CLOSE has only been tested in unit tests. The recorded runs used `--auto-approve`. No run has finished on `qwen3:8b`. We tested that the weekly task is created, not that it fires, and it needs the OpenMinion daemon. Nine runs on three issues is a small sample.

To run it, use a profile with `runtime.memory_enabled` true and `self_improvement.enabled` false. The runs are in `data/triage/`.

## How this differs from related projects

- [FirstBad](https://github.com/Investorquab/firstbad) ([#226](https://github.com/cortensor/community-projects/pull/226)) is the closest. It also finds the release that broke or fixed something in any PyPI package, and an agent can write its test. It runs only the releases its search needs, which is faster. Fixwatch runs them all, so it sees a fix that regressed and came back, and it refuses a check that reads the version number.
- [ReproMinion](https://github.com/gopanihitansh5-collab/reprominion) ([#238](https://github.com/cortensor/community-projects/pull/238)) turns an issue into a script that fails on one pinned version. Fixwatch also wants it to pass on a fixed wheel, and to fail again when the old wheel is relabelled.
- [Gauntlet](https://github.com/codeswithroh/openminion-gauntlet) ([#223](https://github.com/cortensor/community-projects/pull/223)) probes the 10 blocks on one SDK release with several real models. Fixwatch varies the release instead and uses a scripted provider.
- [openminion-veritas](https://github.com/LBCron/openminion-veritas) wrote the fix PRs for #821, #823, #824, #825 and #826. Fixwatch confirms which wheel they shipped in.
- [minionprobe](https://github.com/cortensor/community-projects/pull/138) re-runs its author's own fixes on two releases. Fixwatch covers every wheel in between, on other people's issues.
- [minion-qa](https://github.com/driftwork-dev/minion-qa) ([#200](https://github.com/cortensor/community-projects/pull/200)) audits a repo for release readiness, [pinbump](https://github.com/cortensor/community-projects/pull/150) reads changelogs to suggest a version bump, and [repro-check](https://github.com/cortensor/community-projects/pull/130) checks a bug report before it is filed.

## Limitations

- A check is one reading of the accepted fix, and some cover only part of an issue. FIXED does not mean every symptom in the thread is gone.
- Golden checks and probes use scripted or stub providers, so they are not real-model evidence.
- Some checks call private functions or stub a dependency. If a later release renames those, the check gives "could not run", not BUG.
- The committed results come from Linux. Checks that touch paths, processes or text encodings can behave differently on Windows.
- The gate tests two versions, so an agent's check can still be wrong on one in between. The matrix and `agree` catch that for OpenMinion.
- The agent samples are small: 5 OpenMinion issues, 4 issues in other packages and 12 reviewed scripts.
- `checks_closed/` cells are single runs, not 3.

## Data

- `data/issues.json`, `data/fixes.json`, `data/accepted_fixes.json`: the issues (no bodies), their merged fix PRs, and the PR that was accepted.
- `data/thread_evidence.json`: what each of the 53 threads said on 2026-12-16, read by hand, with links. No command rebuilds it. A comment counts as a verification only if it names a released version and says the fix works there; unclear cases were left empty.
- `data/extract_log.json`, `data/refusals.json`, `data/traces/`: extractor outcomes, token use and streamed SDK events.
- `data/triage/runs.jsonl`: every triage and recall run since 18 December 2026, 16:14 UTC, rejected ones included. Earlier development runs were not kept.
- `data/summarize_log.json`, `data/diagnostics.json`, `releases.json`: the digest run, the `doctor` results and PyPI upload times.

CI (`.github/workflows/`): `matrix.yml` runs the tests, the gate, every check and every probe from scratch on Linux; `pages.yml` publishes the dashboard.

More: [STATUS.md](STATUS.md) · [RELEASE.md](RELEASE.md)

MIT, see [LICENSE](LICENSE).
