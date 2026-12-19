<a href="https://youtu.be/zYlQN0CZZmk"><img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/cortensor.png" alt="Fixwatch on the Cortensor Portal. Click to watch the demo video" width="100%"></a>

# Fixwatch

**Your bug is marked "fixed". Is the fix in the version you can install?** Fixwatch finds out by running the bug on every release. It helps Cortensor builders see which OpenMinion release fixed their bug, and it works on any PyPI package too.

[Demo video (3:03)](https://youtu.be/zYlQN0CZZmk) · [Live dashboard](https://dakshhhhh-ops.github.io/fixwatch/) · [DoraHacks](https://dorahacks.io/build/55414) · [Portal guide](portal/README.md) · [Submission PR #210](https://github.com/cortensor/community-projects/pull/210)

Built for Cortensor Hackathon #5 with the OpenMinion SDK 0.1.27.

| OpenMinion fixes found in a release | Agent runs on the Cortensor Portal | Agent runs on new issues, picked to be testable | SDK bugs of ours the maintainer confirmed |
|---|---|---|---|
| 53 of 53 checked | 4 of 6 accepted | 15 of 16 accepted | 3 |

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/scan.png" alt="Terminal: a scan of click issue 3071 shows the bug only on release 8.3.0" width="100%">

## Try it now

You need [uv](https://docs.astral.sh/uv/). You don't need a key, a model or a clone.

```
curl -O https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/examples/click/3071.py
uvx --from git+https://github.com/Dakshhhhh-ops/fixwatch fixwatch scan click 3071.py --since 8.2.0
```

In Windows PowerShell write `curl.exe`. You get the output in the picture above.

## The problem

You build an agent for Cortensor, install OpenMinion and hit a bug. The issue says it's fixed. But a fix on the `dev` branch doesn't help you until it's in a release, and the tracker doesn't say which release that is. On 15 December, 68 OpenMinion issues carried the label `status:awaiting-release`. We ran 53 of them on every release, and all 53 fixes had already shipped.

## How it works

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/flow.png" alt="Read, write, review, decide, run on every release, ask" width="100%">

| Step | Who does it | What happens |
|---|---|---|
| 1. Read | OpenMinion agent, typed output | Says what triggers the bug. Plain code looks up every quote in the issue |
| 2. Write | OpenMinion agent, two tools | Writes a small script that prints `BUG` or `FIXED`. It asks you before each run |
| 3. Review | OpenMinion subagent, no tools | Can reject a script that tests the wrong bug. It can't approve one the gate refuses |
| 4. Decide | Plain code | Runs the script on the old release, the newest one, and the old one relabelled as new |
| 5. Run | Plain code | Runs the accepted script on every release |
| 6. Ask | OpenMinion agent, one read-only tool | Answers "does this hit me on 8.3.0?", and plain code compares the answer with the scan |

Agents propose. They never decide a verdict. Step 4 is what keeps them honest:

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/gate.png" alt="An honest check says BUG, FIXED, BUG and is accepted. A check that reads the version number says BUG, FIXED, FIXED and is refused" width="100%">

## Running on Cortensor

The question-answering agent ran on Cortensor's network through the Cortensor Portal, on `oss-20b`. It is the only agent that has finished there so far. Plain code accepted 4 of its 6 recorded runs. This is one of them: 4 model calls, one tool call, just under 8 minutes.

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/portal-run.png" alt="The recorded run on the Cortensor Portal: the agent reads the stored result for issue 384 and answers" width="100%">

At first no agent run could finish there. Four things stopped it, and you'll meet them too if you point an OpenMinion app at the Portal:

| What stopped the agent | What we did |
|---|---|
| Long prompts are cut without an error | Keep prompts short. [`context_limit.py`](portal/context_limit.py) shows the cut |
| Good typed answers come back as a 502 | [`relay.py`](portal/relay.py) asks for plain JSON instead |
| The SDK never resends a failed Portal call | The relay sends it again |
| The SDK drops its session after 60 s, but calls took up to 290 s | [`lease.py`](fixwatch/lease.py) holds the session for longer |

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/relay.png" alt="Your OpenMinion app talks to portal/relay.py, which talks to the Cortensor Portal. Plain code then accepts or rejects the answer" width="100%">

The relay works for any OpenMinion app. [`portal/README.md`](portal/README.md) has the steps, every run and every reply, the failed ones included.

## What we found

<a href="https://dakshhhhh-ops.github.io/fixwatch/"><img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/dashboard.png" alt="The dashboard: 53 issues against every OpenMinion release, red for the bug and green for the fix" width="100%"></a>

| What we checked | Result |
|---|---|
| OpenMinion issues labelled `status:awaiting-release` | 68 |
| Can be checked from an installed package | 53 |
| Of those, fix already shipped | 53 of 53 |
| SDK building blocks probed on every release from 0.1.10 | 10, with 37 probes |
| Bugs we reported and the maintainer confirmed | 3: [#1258](https://github.com/openminion/openminion/issues/1258), [#1259](https://github.com/openminion/openminion/issues/1259), [#1284](https://github.com/openminion/openminion/issues/1284) |
| Our fix, waiting for review | [PR #1297](https://github.com/openminion/openminion/pull/1297) for #1284 |
| The same checks on Windows | 114 of 114 runs agree with Linux ([runs](https://github.com/Dakshhhhh-ops/fixwatch/blob/main/measure/windows.json)) |

Every bug in the next picture was reported by a user of another package. The checks behind it are hand-written, and CI runs them on Linux, Windows and macOS.

<img src="https://raw.githubusercontent.com/Dakshhhhh-ops/fixwatch/main/docs/images/packages.png" alt="Twelve bugs in nine packages, one strip of releases each: red where the bug showed, green where it did not, grey for no answer" width="100%">

## How good are the agents?

On 19 December we ran the whole pipeline, with the bug reader, writer, reviewer and gate together, on issues no agent had seen before. The model was OpenAI `gpt-4.1-mini`. We picked closed issues with code that shows the bug and a fix in a release. We wrote a check by hand for each, scanned every release with it, and [committed the answers](https://github.com/Dakshhhhh-ops/fixwatch/commit/fa09c4b) before the first agent run.

| Issue | Runs accepted | Releases where it gives the same answer as our own check |
|---|---|---|
| sqlparse [#826](https://github.com/andialbrecht/sqlparse/issues/826) | 2 of 2 | 16 of 16 |
| pyparsing [#618](https://github.com/pyparsing/pyparsing/issues/618) | 2 of 2 | 32 of 32 |
| cachetools [#451](https://github.com/tkem/cachetools/issues/451) | 2 of 2 | 90 of 90 |
| click [#2897](https://github.com/pallets/click/issues/2897) | 2 of 2 | 26 of 26 |
| Markdown [#1590](https://github.com/Python-Markdown/markdown/issues/1590) | 2 of 2 | 26 of 26 |
| packaging [#1500](https://github.com/pypa/packaging/issues/1500) | 2 of 2 | 18 of 18 |
| more-itertools [#1250](https://github.com/more-itertools/more-itertools/issues/1250) | 2 of 2 | 14 of 14 |
| typeguard [#550](https://github.com/agronholm/typeguard/issues/550) | 1 of 2 | 10 of 11 |

15 of 16 runs were accepted. The one refused was the second typeguard run: all five of the writer's tries used a slightly different class, which raises the right error even on the buggy release, so the gate answered CANNOT_REPRODUCE. The accepted scripts agree with ours on 232 of 233 release results. The one difference is typeguard 4.4.0, where our own check gives no answer: that release raises no error at all, and the agent's script calls that fixed.

**This is not an accuracy score.** It is eight issues, all picked because they can be tested. We dropped four others before the runs, because their newest release still had the behaviour or had no fix. On the four issues we tried earlier, the gate accepted only two. Expect worse results on vague reports.

A run takes one to three minutes and costs one to five cents. [`measure/issues.jsonl`](https://github.com/Dakshhhhh-ops/fixwatch/blob/main/measure/issues.jsonl) has every script, quote and attempt, and [`measure/issues.py`](https://github.com/Dakshhhhh-ops/fixwatch/blob/main/measure/issues.py) says how the issues were picked.

Earlier results, all on `gpt-4.1-mini` unless the row says otherwise:

| Agent | What we tested | Result |
|---|---|---|
| Writer, OpenMinion issues | 5 issues, compared with the hand-written checks | 4 proved. #766 counts since 19 December: its script was right, but crashed on exit on Windows until we fixed the runner |
| Writer, before the bug reader and reviewer existed | 4 issues in other packages | 2 accepted, both right |
| Reviewer | 12 scripts labelled beforehand, twice | First pass: 6 of 6 wrong ones rejected, but only 3 of 6 good ones approved. After we changed how answers are checked: all 6 good ones approved, and 1 wrong one let through |
| `ask --package` given the whole scan | 8 questions about scanned releases, 8 about releases nobody ran | 8 right. The other 8 were wrong, and plain code rejected all 8 |
| `ask --package` looking up one release (shipped) | 3 first questions and 6 follow-ups, then we stopped for cost | 3 of 3 first questions right. In 4 of 6 follow-ups the model looked up the right release but repeated its previous answer, and plain code rejected those |
| `ask --issue`, Cortensor Portal, `oss-20b` | 6 recorded runs on one issue | 4 accepted |
| Triage | 9 runs on 3 issues | 8 accepted |
| Writer, local `qwen3:8b` | 6 OpenMinion issues | 0 proved |

## The OpenMinion SDK in Fixwatch

| Building block | Where Fixwatch uses it |
|---|---|
| Agents and sessions | The writer, the bug reader and `ask`. `ask --then` continues the same thread |
| Models | Cortensor Portal, OpenAI and local Ollama, through `openminion setup` |
| Tools | `read_issue`, `read_scan`, `try_check` and others, all `@tool` functions |
| Permissions | `try_check` is `dangerous=True`, so you approve each script before it runs |
| Delegation | `subagent()` for the reviewer, `Handoff` for the triage auditor |
| Typed output | The bug spec, the review and the audit |
| Memory, skills and tasks | `fixwatch triage` writes a note, follows a closure policy and schedules a weekly reminder |
| Diagnostics | Token counts per run, and `openminion doctor` on 22 installed versions |

[BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) says what worked in each block and what didn't.

## What doesn't work yet

- On Cortensor, only `ask --issue` has finished. The agents that read, write and review ran on `gpt-4.1-mini`. Moving them to the Portal is the next step.
- The Portal's models were often full on the morning of 19 December, so `ask --package` has no accepted answer there yet.
- The eight issues above were picked to be testable, so they say nothing about the average issue. The agents also can't prove a bug that is still open in the newest release. `scan` can.
- FIXED means the accepted fix works on that release. It doesn't mean the issue is ready to close.
- Check scripts come from public issue text and run as your user. The approval prompt is not a sandbox, so read a script before you allow it.

## Reference

Open a section for the commands, the method and the raw numbers.

<details>
<summary><b>Use it on any PyPI package: scan, issue, ask, GitHub Action</b></summary>

### Use it on any PyPI package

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

**Ask about a saved scan.** The agent looks the release up with one READ_ONLY tool and reports the row it gets back. The row is worked out in code, so the agent does not reason about the scan. Plain code then compares the reply with the stored scan, rejects it if the agent looked up another release or none, and prints what the scan says. A release nobody ran comes back as "not tested". `--then` asks about another release on the same thread. From a clone:

```
uv run fixwatch ask --package click --issue 3071 --version 8.3.0 --then 8.3.1
```

**Why the row comes from code.** The first version gave the agent the whole scan. On `gpt-4.1-mini`, over the four example scans:

| The release asked about | Accepted |
|---|---|
| was scanned (4 with the bug, 4 without) | 8 of 8, after one earlier run where the SDK dropped the answer |
| was not scanned | 0 of 8: the model said "not affected" 5 times, and "not tested" with a wrong release to move to 3 times |

Plain code rejected all 8 wrong answers. These totals include 10 follow-up questions: 4 of 4 accepted on scanned releases, 0 of 6 on the others. All 17 answers are in [`measure/ask-openai/ask.jsonl`](measure/ask-openai/ask.jsonl). The lookup version got 3 of 3 first questions right, and 2 of 6 follow-ups. In the other four the model called `read_scan` for the right release and then repeated its previous answer, and plain code rejected those too ([`measure/ask-lookup/ask.jsonl`](https://github.com/Dakshhhhh-ops/fixwatch/blob/main/measure/ask-lookup/ask.jsonl)). If a follow-up is rejected, ask again without `--then`. The scan's own answer is printed either way. On the Cortensor Portal, `ask --package` has no accepted answer so far, because `oss-20b` did not reply in time.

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

[`any-package.yml`](https://github.com/Dakshhhhh-ops/fixwatch/blob/main/.github/workflows/any-package.yml) runs all twelve examples this way on Linux, Windows and macOS and compares every release with the stored run.

Limits: final releases only, Python 3.12, and the package must install there. The agents can't prove a bug that is still open in the newest release, because there is no fixed release to test against; use `scan` for those. `fetch`, `triage` and `checklist` are for OpenMinion only.

**The approval prompt is not a sandbox.** Scripts come from public issue text and run with full network and filesystem access as your user, although they see no tokens. Read them first. Run untrusted batches, and anything with `--auto-approve`, in a VM or a container.

</details>

<details>
<summary><b>Run it from a clone: every command</b></summary>

### Run it from a clone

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

</details>

<details>
<summary><b>How a check is run: isolation, hashes, verdicts</b></summary>

### How a check is run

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

</details>

<details>
<summary><b>Results on OpenMinion in full</b></summary>

### Results on OpenMinion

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

**The full run was reproduced twice.** On 18 December, CI run [50348097686](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50348097686) started from empty environments and gave the same outcome in all 446 issue-check cells and all 703 probe cells. On 19 December, run [50427805001](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/50427805001) did it again on the final code, with the same outcome in every cell. It took 35 minutes.

Full matrix: [REPORT_GOLDEN.md](REPORT_GOLDEN.md). Raw runs: `results/golden/<issue>.json`.

</details>

<details>
<summary><b>What works and what is broken in the SDK</b></summary>

### What works and what is broken in the SDK

Each of the 37 probes tests one behaviour on every wheel from 0.1.10 to 0.1.27 plus `dev`, with a scripted offline provider. 33 pass on 0.1.27 and none regressed. The other four:

| Broken | Releases | Upstream |
|---|---|---|
| `subagent()` loses its parent's agent profile | all, and `dev` | [#949](https://github.com/openminion/openminion/issues/949) |
| `capability_report()` marks the provider serving turns as disabled | all, and `dev` | [#1258](https://github.com/openminion/openminion/issues/1258), ours, confirmed |
| A public `ProviderError` loses its code and is retried 9 times | all, and `dev` | [#1259](https://github.com/openminion/openminion/issues/1259), ours, confirmed |
| HTTP 413 "request too large" is retried 9 times | 0.1.18 to `dev` | #1074, no longer public |

A third bug of ours, found by hand, is also confirmed: `file.search` skips files over 200,000 bytes and reports no match ([#1284](https://github.com/openminion/openminion/issues/1284)). The fix is open as [PR #1297](https://github.com/openminion/openminion/pull/1297), not reviewed yet. We posted tested fix proposals for #1258 and #1259 too, and the maintainer has both on hold. We also added evidence to [#725](https://github.com/openminion/openminion/issues/725) and [#1080](https://github.com/openminion/openminion/issues/1080).

Read more: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) (per block, with workarounds), [BLOCKS_MATRIX.md](BLOCKS_MATRIX.md) (per release), [BUG_REPORTS.md](BUG_REPORTS.md) and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

</details>

<details>
<summary><b>The extractor for OpenMinion issues, and the local model setup</b></summary>

### The extractor, for OpenMinion issues

`fixwatch extract` is the writer and the gate from above, pointed at OpenMinion's backlog. It also reads the fix PRs and the maintainer's last comment through a READ_ONLY tool, `read_fix`. It has no bug spec or reviewer. What the model says about its own script is never used: only recorded runs count.

The relabelling step is there because a script that only compares version numbers would pass otherwise. Fixwatch copies the old wheel's venv and changes its folder name, metadata and `__version__`. An honest check still says BUG there. The gate can still be fooled by a script that looks for a new function name, reads the package's source, or hashes files to spot the copy. Comparing with the hand-written checks (`fixwatch agree`) and a human reader are the defence against that.

#### Extractor result so far

On `gpt-4.1-mini` (2026-12-17) it proved 4 of 5 issues. Proved means the matrix gives BUG on the reported wheel and FIXED from the fix onward, the same as the hand-written check.

| Issue | Result | LLM calls | Input / output tokens | Cost | Time |
|---|---|---|---|---|---|
| #752 | proved, fixed in 0.1.23 | 6 | 27,030 / 1,426 | $0.011 | 47 s |
| #857 | proved, fixed in 0.1.25 | 6 | 21,146 / 1,411 | $0.010 | 46 s |
| #950 | proved after 2 feedback turns, fixed in 0.1.26 | 14 | 56,246 / 4,008 | $0.027 | 109 s |
| #766 | proved, fixed in 0.1.23 | 7 | 31,818 / 1,911 | $0.014 | 82 s |
| #474 | no script: the SDK answered with a canned reply before any tool call | 2 | 4,615 / 724 | $0.003 | 50 s |

With a smoke test and failed attempts, that day took 41 LLM calls, 162,807 input tokens (29,184 cached) and 12,001 output tokens, $0.076 in total on our own OpenAI key. Free Groq refused every request, because OpenMinion's first one (about 9.2k tokens) is over its 8,000 tokens-per-minute cap.

#766 was right on Linux from the start. On Windows it ended with an error, because Windows will not delete a temp folder while a database file in it is open. The runner now allows for that, so the gate accepts the same script there too.

Local `qwen3:8b` on a 6 GB GPU proved 0 of 6: its scripts crashed on names the model invented, and the gate accepted none. Logs: `data/extract_log.ollama.json`. The committed agent results come from Linux, so [AGREEMENT.md](AGREEMENT.md) shows 4 of 4.

#### Model setup (local Ollama)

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

</details>

<details>
<summary><b>Triage: can this issue close?</b></summary>

### Triage: can this issue close?

`fixwatch triage --issue N` puts most of the SDK in one run, and plain code checks every step:

1. A lead agent reads the result and the checklist, and passes them through a `Handoff` to an auditor with typed output.
2. On the same thread, under the [closure-policy](skills/closure-policy/SKILL.md) skill, the lead answers KEEP_OPEN or CAN_CLOSE.
3. It writes a note with `memory.write` and a weekly reminder with `task.schedule`. Both are refused unless they match the stored facts. `--recall` finds the note from a new session.

On `gpt-4.1-mini`, 8 of 9 runs were accepted: 3 of 3 on #384, 3 of 3 on #474 and 2 of 3 on #478. In the ninth the auditor reworded a field it had to copy. The note was recalled in all 9. An accepted run took 27 or 28 LLM calls, 82 to 101 s and about $0.03.

**You don't need a model for this decision.** Every checked issue still has open items, so the answer is always KEEP_OPEN and plain code knows it. That makes triage a fair test of the SDK. It did need the gate: in one development run the model wanted to close #384 with five items open.

Limits: CAN_CLOSE has only been tested in unit tests. The recorded runs used `--auto-approve`. No run has finished on `qwen3:8b`. We tested that the weekly task is created, not that it fires, and it needs the OpenMinion daemon. Nine runs on three issues is a small sample.

To run it, use a profile with `runtime.memory_enabled` true and `self_improvement.enabled` false. The runs are in `data/triage/`.

</details>

<details>
<summary><b>How this differs from related projects</b></summary>

### How this differs from related projects

- [FirstBad](https://github.com/Investorquab/firstbad) ([#226](https://github.com/cortensor/community-projects/pull/226)) is the closest. It also finds the release that broke or fixed something in any PyPI package, and an agent can write its test. It runs only the releases its search needs, which is faster. Fixwatch runs them all, so it sees a fix that regressed and came back, and it refuses a check that reads the version number.
- [ReproMinion](https://github.com/gopanihitansh5-collab/reprominion) ([#238](https://github.com/cortensor/community-projects/pull/238)) turns an issue into a script that fails on one pinned version. Fixwatch also wants it to pass on a fixed wheel, and to fail again when the old wheel is relabelled.
- [Gauntlet](https://github.com/codeswithroh/openminion-gauntlet) ([#223](https://github.com/cortensor/community-projects/pull/223)) probes the 10 blocks on one SDK release with several real models. Fixwatch varies the release instead and uses a scripted provider.
- [openminion-veritas](https://github.com/LBCron/openminion-veritas) wrote the fix PRs for #821, #823, #824, #825 and #826. Fixwatch confirms which wheel they shipped in.
- [minionprobe](https://github.com/cortensor/community-projects/pull/138) re-runs its author's own fixes on two releases. Fixwatch covers every wheel in between, on other people's issues.
- [minion-qa](https://github.com/driftwork-dev/minion-qa) ([#200](https://github.com/cortensor/community-projects/pull/200)) audits a repo for release readiness, [pinbump](https://github.com/cortensor/community-projects/pull/150) reads changelogs to suggest a version bump, and [repro-check](https://github.com/cortensor/community-projects/pull/130) checks a bug report before it is filed.

</details>

<details>
<summary><b>Limitations of the checks</b></summary>

### Limitations

- A check is one reading of the accepted fix, and some cover only part of an issue. FIXED does not mean every symptom in the thread is gone.
- Golden checks and probes use scripted or stub providers, so they are not real-model evidence.
- Some checks call private functions or stub a dependency. If a later release renames those, the check gives "could not run", not BUG.
- The committed results come from Linux. On Windows we ran all 57 checks on two releases each, the last one with the bug and the newest, and all 114 runs agreed. The releases in between were not run there.
- The gate tests two versions, so an agent's check can still be wrong on one in between. The matrix and `agree` catch that for OpenMinion.
- The agent samples are still small: 5 OpenMinion issues, 12 issues in other packages and 12 reviewed scripts.
- `checks_closed/` cells are single runs, not 3.

</details>

<details>
<summary><b>Data and CI</b></summary>

### Data

- `data/issues.json`, `data/fixes.json`, `data/accepted_fixes.json`: the issues (no bodies), their merged fix PRs, and the PR that was accepted.
- `data/thread_evidence.json`: what each of the 53 threads said on 2026-12-16, read by hand, with links. No command rebuilds it. A comment counts as a verification only if it names a released version and says the fix works there; unclear cases were left empty.
- `data/extract_log.json`, `data/refusals.json`, `data/traces/`: extractor outcomes, token use and streamed SDK events.
- `data/triage/runs.jsonl`: every triage and recall run since 18 December 2026, 16:14 UTC, rejected ones included. Earlier development runs were not kept.
- `data/summarize_log.json`, `data/diagnostics.json`, `releases.json`: the digest run, the `doctor` results and PyPI upload times.

CI (`.github/workflows/`): `matrix.yml` runs the tests, the gate, every check and every probe from scratch on Linux; `pages.yml` publishes the dashboard.

</details>

## License

MIT, see [LICENSE](LICENSE).
