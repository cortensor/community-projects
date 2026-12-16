# Fixwatch

Fixwatch checks OpenMinion's `status:awaiting-release` issues against the wheels people actually install. Each issue gets a small check script. Fixwatch runs it 3 times on every released `openminion` wheel, from the version the bug was reported against up to 0.1.27, plus the `dev` branch. It records which release first shows the fixed behaviour.

**Result** (Linux CI run [49626545939](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/49626545939), openminion 0.1.27 and `dev` 9240d6d): 68 issues were open under `status:awaiting-release` on 2026-12-15. 53 of them can be checked from an installed wheel, and for all 53 the fix the label tracks already shows in a released wheel. 41 first show it in 0.1.24, 0.1.25 or 0.1.26, and none needed 0.1.27. So these issues are waiting on acceptance, not on a release. Each FIXED verdict rests on the same check giving BUG on an older release (the control) and FIXED on every later release and on `dev`, 3 runs per cell. A check tests the accepted fix, and for 8 issues that is narrower than the title: #478's title bug, for example, still reproduces and is not counted. The other 15 issues can't be checked from a wheel, and each has a typed reason. One row per fixed issue, with its PRs and control: [ACCEPTANCE.md](ACCEPTANCE.md).

Built with the OpenMinion Python SDK (`openminion==0.1.27`) for Cortensor Hackathon #5.

## The problem

OpenMinion applies `status:awaiting-release` when a fix is merged to `dev`. The issue stays open until the fix is accepted from a published package. On 2026-12-15, 68 issues were open under that label:

https://github.com/openminion/openminion/issues?q=label%3Astatus%3Aawaiting-release

The list doesn't tell you which fixes have already reached a wheel, which release they arrived in, which are on `dev` only, and which still reproduce. Fixwatch gathers per-wheel evidence for that acceptance. Closing an issue stays the maintainer's decision.

The title is not always what the label tracks. For 8 of the 68 issues, the fix the maintainer accepted is narrower than the issue title, or it lives only in `docs/` or `examples/`. Neither folder ships in the wheel or the sdist. See [STILL_REPRODUCES.md](STILL_REPRODUCES.md).

## Why this matters for Cortensor

The OpenMinion SDK is Cortensor's agent stack, and builders install it from PyPI. While a fixed issue keeps its `status:awaiting-release` label, a user reading the tracker can't tell whether the wheel they already have contains the fix. Fixwatch answers that per issue with the first release that shows the fix and an older release that still shows the bug. Maintainers can use the same evidence when they decide whether to close an issue.

## Results

From Linux CI run 49626545939 on commit a0f2245: 53 checks x 3 repeats on every release from each issue's reported version to 0.1.27, plus `dev` 9240d6d.

| Verdict | Issues |
|---|---|
| FIXED in a released wheel, still labelled awaiting-release | 53 |
| STILL_REPRODUCES on 0.1.27 and `dev` | 0 |
| FLAKY or INCONCLUSIVE | 0 |
| Not checkable from a wheel, typed reason | 15 |

53 of 53 is the expected shape, not a sign of easy checks: the label is applied when a fix merges to `dev`, so most labelled fixes have since shipped. What Fixwatch adds is which wheel each one arrived in, and a BUG control on the wheel before it.

First fixed in: 0.1.12 (1), 0.1.17 (1), 0.1.18 (3), 0.1.21 (1), 0.1.22 (1), 0.1.23 (5), 0.1.24 (19), 0.1.25 (15), 0.1.26 (7). None needed 0.1.27.

Some rows:

- #474 first fixed in 0.1.25. The sync half was fixed earlier, but the async half waited on #833.
- #612 first fixed in 0.1.25. #614 was judged incomplete.
- #868 first fixed in 0.1.26. Its check can't run on the reported 0.1.24 (`err`), because the code under test arrived later, so its control is the BUG on 0.1.25.
- #678 first fixed in 0.1.21. The gate in the title stays unwired on purpose. The check tests the accepted fixes, #690 and #723.
- #478 first fixed in 0.1.24, via #796, the fix the label tracks. The freshness-guard bug in the title was never approved and still reproduces on 0.1.27 and `dev`. Its check is kept in `checks/not_in_wheel/478.py`, outside the matrix ([STILL_REPRODUCES.md](STILL_REPRODUCES.md)).

Testing the accepted fix rather than the first draft moved four first-fixed releases later: #474 and #612 to 0.1.25, #483 and #484 to 0.1.24.

[ACCEPTANCE.md](ACCEPTANCE.md) lists each FIXED issue with its merged PRs, the first wheel that shows the fix and the releases that still give BUG, grouped by release.

Full matrix: [REPORT_GOLDEN.md](REPORT_GOLDEN.md). Every run's exit code, duration, output tail and output hash is in `results/golden/<issue>.json`, along with the check script's hash and the `dev` commit it ran against.

## Run it

You need [uv](https://docs.astral.sh/uv/) and git. You don't need an API key or a model. `uv run` builds the project venv on first use, so there is nothing to activate. Every command below works as written in Windows PowerShell and in a Linux or macOS shell.

```
git clone https://github.com/Dakshhhhh-ops/fixwatch
cd fixwatch
uv run --extra test pytest -q tests
uv run fixwatch report --source golden
```

Use `--extra test`: plain `uv run pytest` fails with `Failed to spawn: pytest`, because pytest is an optional extra. The tests run offline (no network, no model). `report` rebuilds `REPORT_GOLDEN.md` and `ACCEPTANCE.md` from the committed runs. A stored result whose check script has changed since it ran is left out, and `report` prints a warning with the count.

### Quick check: one issue, fresh evidence

A stored cell is never re-run unless its check script changes, so delete the issue's result file first. `git restore results/golden/612.json` brings it back.

```
rm results/golden/612.json
uv run fixwatch matrix --source golden --issue 612 --versions 0.1.24,0.1.25,0.1.27 --repeats 1
uv run fixwatch report --source golden
```

On a cold cache this takes about 3 minutes. Each version needs a venv (30 to 60 s the first time), and each run takes 25 to 60 s on Windows, mostly openminion's import time. It prints one line per version, for example `#612  0.1.25 FIXED  rc=[0]`, and then the verdict.

### Full golden matrix

```
uv run fixwatch matrix --source golden
```

This runs 53 checks x (reported version .. 0.1.27, plus `dev`) x 3 repeats. The last Linux CI run (all 53 checks, 3 repeats) took 43 minutes. Allow several hours on Windows. Each run is killed after 300 s (exit 124, counted as could not run). Nothing prints until the first version of the first issue finishes. Results are saved after every version, so if you stop it, the next run resumes. Useful flags:

- `--issue N` runs one issue.
- `--versions 0.1.26,0.1.27,dev` limits the columns.
- `--repeats 1` runs once per cell.
- `--refresh-dev` reinstalls `dev` from the branch HEAD and re-runs only the `dev` cells.

Venvs are cached in `~/.cache/fixwatch/venvs/<version>`. Set `FIXWATCH_CACHE` to put them somewhere else, for example a throwaway folder.

`uv run fixwatch fetch` needs `gh`. It writes `data/issues.json` (number, title, labels, dates, author; no bodies), the gitignored `data/issues_full.json` (the same issues with their bodies, which are third-party text) and `data/fixes.json` (for each issue, the merged fix PRs that cross-reference it, with their changed files, and the last maintainer comment). A cached `fixes.json` entry is looked up again only when the issue has changed since. Once you run it, the counts above stop matching. A check whose issue has since closed is skipped unless you pass `--versions`.

## How it works

**Check contract.** Every check script decides with one rule, enforced in `fixwatch/runner.py`:

| Run result | Counts as |
|---|---|
| exit 1 and a line that starts with `BUG:` | the reported bug is present |
| exit 0 and a line that starts with `FIXED:` | the fixed behaviour is observed |
| anything else: crash, timeout, missing marker, exit 3 | could not run (`err`) |

A Python crash also exits 1, which is why the marker is required. An unmarked exit 1 never counts as BUG. The marker has to start the line, so `DEBUG:` doesn't count as `BUG:` and `UNFIXED:` doesn't count as `FIXED:`. 41 of the 53 golden checks also set `sys.excepthook` to exit 3, so an import error on an old version reads as "could not run". In the others, a crash exits 1 with no `BUG:` line and is counted the same way.

**Cells.** A cell is one check on one version, run 3 times. All 3 FIXED gives `ok`, all 3 BUG gives `BUG`, a FIXED/BUG mix gives `~` (flaky), and any run that could not run gives `err`.

**Isolation.** Each version gets its own cached uv venv. `dev` is installed from the branch HEAD, and its commit is recorded from the wheel's `direct_url.json`. Each run happens in a fresh temporary directory, which also serves as `HOME`, `TEMP` and `OPENMINION_HOME`. The environment is allowlisted: `PATH` and a few OS variables, with no tokens, no `OPENMINION_*` and no `PYTHON*`. Runs use `python -I`, so user site-packages and the script's directory are not on the import path. A run that hits the timeout has its whole process tree killed.

**Resume and re-runs.** Results are stored per issue, keyed by the check script's sha256 (with line endings normalised, so a Windows checkout matches). A stored cell is kept until the script changes. If the script changes, that issue's cells are discarded and run again. When `dev` moves to a new commit, only the `dev` cell is re-run. A new release only adds its own column.

**Reported version.** This is the newest PyPI release uploaded before the issue was opened (`releases.json`). It is inferred from the date, not taken from what the reporter had installed. A golden check must give BUG there, which is the negative control for every FIXED verdict. The one exception is #868: its code under test arrived after the reported 0.1.24, so the check exits 3 there and its control is the BUG on 0.1.25.

**Accepted-fix scoping.** A check tests the fix the label tracks, not always the bug in the title. Golden checks are written against the fix PR and the maintainer's last scope comment. In #790, for example, the 1200-character cap was kept on purpose, and the accepted fix was the truncation facts added to the tool message. The check tests for those facts. Where the accepted fix is docs-only, no wheel can show it, so the issue is listed with a typed reason instead of being checked (see below).

## Checks

- Golden checks, `checks/*.py` (53): written by hand from the issue, the fix PR and the maintainer's comments. Each one was run on the reported version (BUG, except #868, see above) and on 0.1.27. [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md) gives each check's exit codes, a confidence level, and what it does not cover.
- Not in the matrix, `data/golden_skips.json` (15 issues), each with a typed reason:

  | Reason | Issues | Meaning |
  |---|---|---|
  | `NOT_IN_WHEEL` | 7 | the bug is in repo files, CI or docs that the wheel doesn't contain |
  | `FIX_NOT_IN_WHEEL` | 5 | the accepted fix is docs, examples or tests only (#526, #779, #1005, #1054, #1133) |
  | `NEEDS_SERVICE` | 1 | needs a live PostgreSQL database |
  | `NEEDS_MODEL` | 1 | needs a provider that makes a real tool call |
  | `FLAKY_UPSTREAM` | 1 | a race that reproduces in about half of runs |

  For #526, #779, #1005 and #1133, the first-draft check tested the title bug. That check is kept in `checks/not_in_wheel/` for reference and stays out of the matrix, because the behaviour it looks for was ruled out of scope by the maintainer. The same folder holds #478's title-bug check: the label tracks #796, which `checks/478.py` tests.
- Agent checks, `checks/agent/*.py`, created by `fixwatch extract` (see the extractor result below). Judged by the same runner and contract. `fixwatch agree` compares them with the golden checks (`AGREEMENT.md`).
- Regression guard, `checks_closed/*.py` (23): one check per closed `bug` issue, each written from its fix PR's tests. Each was run once per cell on the last release before the fix, the first release after it, 0.1.27 and dev. 21 closed fixes still hold on 0.1.27 and dev. #605 needs a rerun (its 0.1.27 cell failed with a full disk) and #606 has not been run. Not part of `fixwatch matrix`. Details: [checks_closed/FINDINGS.md](checks_closed/FINDINGS.md).

Some golden checks call private functions (`_coerce_output`, `_register_tools_for_run`, `_direct_tool_request_name`, ...) or stub a missing dependency (#663 stubs web3). If a later release renames those, the check gives "could not run", not BUG.

## Verdicts

`fixwatch/verdict.py` computes one verdict per issue from the row of cells. It is a pure function with no I/O.

| Verdict | Meaning |
|---|---|
| `FIXED` | The latest wheel shows the behaviour the check tests. `first_fixed_in` is where the final unbroken fixed streak starts. `<=X` means the bug never reproduced on any tested version. `>A,<=B` means the cells between the last BUG (A) and the first FIXED (B) could not run, so the fix landed somewhere in that range. Any such cells are listed under `gaps`. This is evidence for the published-package acceptance the label waits on. Closing the issue is the maintainer's call. |
| `REGRESSED_THEN_FIXED` | It was fixed, broke again in a later release, and is fixed on the latest wheel. Both versions are recorded. |
| `FIXED_IN_WHEEL_REGRESSED_ON_DEV` | The latest wheel is fixed, but `dev` shows the bug again. |
| `STILL_REPRODUCES` | The bug is present on the latest wheel, and `dev` does not show the fix (BUG, could not run, or not run). |
| `FIXED_ON_DEV_NOT_IN_WHEEL` | The bug is present on the latest wheel and fixed on `dev`. The fix has not shipped yet. |
| `FLAKY` | The 3 runs on the latest wheel disagreed. |
| `INCONCLUSIVE` | The check could not run on the latest wheel, or no released version ran. |

## OpenMinion SDK workflow: the extractor

`fixwatch extract` uses an OpenMinion agent to write a check for an issue, and accepts it only on recorded evidence.

```
 data/issues.json + issue body (data/issues_full.json, else gh) + data/fixes.json
       |
       v  every merged fix PR changes only files outside src/?  -> FIX_NOT_IN_WHEEL (no model call)
       v  one issue (trimmed: summary, repro, expected, actual; fix proposals dropped)
 +-------------------------------------------------------------+
 | Agent(instructions, tools=[read_fix, try_check],            |
 |       session_id="fixwatch-extract-<issue>")                |
 |                                                             |
 |   model calls read_fix() first -> merged fix PRs (title,    |
 |     files) + last maintainer comment                        |
 |   model writes script ---> try_check(code, version)         |
 |                              @tool(dangerous=True)          |
 |                                    |                        |
 |                                    v                        |
 |                     approval_callback(tool, args, id)       |
 |                       sha256(version + code) approved       |
 |                       before? -> run (an --auto-approve     |
 |                       entry never counts for a human prompt)|
 |                       else show script, ask y/N             |
 |                                    |                        |
 |                                    v                        |
 |                     runner.run_once(script, version,        |
 |                                     timeout=90)             |
 |                     same isolation as the matrix            |
 |                                    |                        |
 |             exit code, stdout, stderr appended to log       |
 |                                    |                        |
 |   not proven? up to 2 fresh turns that carry the previous   |
 |   script and its real output ("your check exited 0 on X")   |
 +-------------------------------------------------------------+
       |
       v
 decide(issue, version, log, reply)      pure function, no model
   a logged run exited 1 with a BUG: line on the reported version -> READY, script saved
   reply says "REFUSE NEEDS_SECRET|NEEDS_SERVICE|NO_RUNNABLE_REPRO" -> typed refusal
     ...but BUG printed under no real if, and a control run on a
        newer version did not give FIXED                            -> CANNOT_REPRODUCE
   ran, never proven                                               -> CANNOT_REPRODUCE
   never ran a check                                               -> NO_RUNNABLE_REPRO
   every fix PR outside src/ (checked before the agent runs)       -> FIX_NOT_IN_WHEEL
       |
       v
 fixwatch matrix --source agent -> results/agent/<issue>.json -> verdict() -> REPORT.md
 fixwatch agree -> AGREEMENT.md (agent vs golden verdicts, usage totals)
```

- The feedback turns are fresh `agent.run` calls, not `thread_id=` follow-ups. On 0.1.27, continuing the thread returned a canned "could not safely update the task conditions" reply (see [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md)).
- What the model says about its own script is never used.
- Sometimes the model pastes the script into its reply instead of calling `try_check`. In that case Fixwatch runs that script through the same approval gate and records it with `by: fixwatch`. This works around the model not calling the tool. It is not SDK behaviour.
- Approvals are stored in `.fixwatch/approved.json`, keyed by the sha256 of the version plus the script, so you aren't asked again about the same script on the same version. An entry written under `--auto-approve` never stands in for a human approval.
- Token, call and duration counts come from each `agent.run` result's `stats`. They are saved per issue in `data/extract_log.json` and summed in `AGREEMENT.md`.
- A `ProviderError` ends the issue with whatever the log holds.

<!-- EXTRACTOR -->

### Extractor setup (local Ollama)

Extraction needs the issue bodies, which are not committed. Run `uv run fixwatch fetch` first (needs `gh`), or have `gh` logged in so `extract` can fetch each body.

```
ollama pull qwen3:8b
ollama create qwen3-8b-12k -f ollama/Modelfile
uv run openminion setup --provider ollama --model qwen3-8b-12k --no-chat
```

`ollama/Modelfile` is `qwen3:8b` with `num_ctx 12288`. Without it, Ollama picks its default context from VRAM (4096 on a 6 GB GPU) and silently cuts longer prompts. OpenMinion can't set `num_ctx` itself (openminion#725). See [BUG_REPORTS.md](BUG_REPORTS.md).

`setup` writes to `~/.openminion` by default. To leave an existing setup alone, set `OPENMINION_HOME` to a new folder first (`export OPENMINION_HOME=$PWD/.omhome`, or `$env:OPENMINION_HOME="$PWD\.omhome"` in PowerShell).

On a local model, two timeouts must be raised in the `agents.json` that `openminion setup` writes. Without this, the first run ends with `ProviderError TIMEOUT`:

- `provider_config_overrides.timeout_seconds`: `600`. The Ollama default is 60 s (openminion#898).
- `brain_turn_timeout_seconds`: `1200`. The default of 300 s is not extended by `Agent.run(timeout_seconds=...)` (openminion#770).

Two more settings in the same file:

- `providers.ollama.tool_call_strategy`: `"hybrid"`. The default `"fallback"` sends no native `tools` payload, so the model sees tool names and descriptions but not their argument schemas.
- `runtime.memory_enabled`: `false`. With memory on, the SDK writes a critique after each turn and feeds it into later turns, so notes from one issue show up in the prompt for the next.

Set `providers.ollama.model` and the `ollama` entry under `agents.openminion.model_connections` to `qwen3-8b-12k`.

Then:

```
uv run fixwatch extract --issue 474
uv run fixwatch matrix --source agent --issue 474   # only if extract printed READY
uv run fixwatch report
uv run fixwatch agree
```

`agree` writes `AGREEMENT.md`: verdict and `first_fixed_in` agreement on the issues that have both an agent and a golden result, what each side did with every issue, and the extractor's usage totals.

`extract` without `--issue` walks every issue and resumes where it stopped.

**The approval gate is not a sandbox.** The prompt shows you each script before it runs. Every run (extractor or matrix) gets an allowlisted environment, `python -I` and a fresh temporary home, so it sees no tokens and no existing OpenMinion state. The code still has full network and filesystem access as your user. Scripts come from public issue text. Run untrusted batches, and anything with `--auto-approve`, inside a VM or a container.

## CI

`.github/workflows/matrix.yml` runs on every push to `main` and on manual dispatch, on Ubuntu with Python 3.12. It installs the project, runs the tests, deletes `results/golden/` so that nothing is resumed from a committed Windows run, runs the full golden matrix with 3 repeats, and uploads `results/` and `REPORT_GOLDEN.md` as the `fixwatch-golden` artifact. A newer push cancels a run that's still in progress. Run [49626545939](https://github.com/Dakshhhhh-ops/fixwatch/actions/runs/49626545939) completed green on commit a0f2245 in 43m13s over all 53 checks. The committed `results/golden/` and `REPORT_GOLDEN.md` are taken from its artifact.

## How this differs from related projects

- openminion-veritas ([LBCron/openminion-veritas](https://github.com/LBCron/openminion-veritas)) wrote and merged the fix PRs for #821, #823, #824, #825 and #826. Fixwatch independently confirms that those fixes shipped, and in which wheel. It doesn't verify patches of its own.
- minion-qa ([driftwork-dev/minion-qa](https://github.com/driftwork-dev/minion-qa), [community-projects #200](https://github.com/cortensor/community-projects/pull/200)) audits a repo for release readiness. Fixwatch starts from OpenMinion's own bug backlog.
- pinbump ([community-projects #150](https://github.com/cortensor/community-projects/pull/150)) reads the changelog to suggest a version bump. Fixwatch runs code on each wheel instead.
- repro-check ([community-projects #130](https://github.com/cortensor/community-projects/pull/130)) checks a bug-report draft before it is filed. Fixwatch works after the fix is merged.
- minionprobe ([community-projects #138](https://github.com/cortensor/community-projects/pull/138)) re-runs its author's own fixes on two releases, with the old release as a control. Fixwatch uses the same old-versus-new control, but runs it across every wheel in between, on other people's issues.

## Limitations

- The committed results come from Linux CI. Fixwatch was built on Windows 11, and a check that touches paths, processes or text encodings can behave differently there. An earlier Windows run gave #805 no BUG cell because its check decoded child output with the Windows code page. Checks now decode subprocess output as UTF-8.
- A check encodes one reading of the accepted fix. Some cover only part of an issue (see `checks/GOLDEN_NOTES.md`). A FIXED verdict means the behaviour this check looks for is fixed, not that every symptom in the thread is gone. Acceptance can need more than one check. #790's acceptance list, for example, includes neighbour controls that the check does not run.
- The reported version comes from the issue date.
- Golden checks that use private APIs can stop running on a later release (they give "could not run", not a verdict).
- The extractor runs on a local 8B model (Ollama `qwen3:8b`, 6 GB GPU). It is slow on long tool-using turns and often writes a check that doesn't prove the bug. The accept rule keeps those checks out, so many issues end without an agent check. All 53 matrix checks are hand-written.
- The Cortensor Portal was not tested (no Portal key).
- Issues that need a live provider, a secret or an outside service are listed with a typed reason, not checked.
- Checks run untrusted code without a sandbox (see above).
- `checks_closed/` cells are single runs, not the matrix's 3.

## Docs

[ACCEPTANCE.md](ACCEPTANCE.md) · [STATUS.md](STATUS.md) · [RELEASE.md](RELEASE.md) · [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) · [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) · [STILL_REPRODUCES.md](STILL_REPRODUCES.md) (checks that first disagreed with the label) · [checks/GOLDEN_NOTES.md](checks/GOLDEN_NOTES.md) · [checks_closed/FINDINGS.md](checks_closed/FINDINGS.md) · [BUG_REPORTS.md](BUG_REPORTS.md)

## Data

- `data/issues.json`: open awaiting-release issues, no bodies.
- `data/issues_full.json`: the same with bodies, gitignored.
- `data/fixes.json`: merged fix PRs and the last maintainer comment per issue.
- `data/golden_skips.json`: typed skips.
- `data/refusals.json`, `data/extract_log.json`: extractor outcome and usage per issue (written by `extract`).
- `data/traces/<issue>.jsonl`: the extractor's streamed SDK events per issue, trimmed to 200 characters per field (written by `extract`).
- `releases.json`: PyPI upload time per version (sets the reported version).

## License

MIT, see [LICENSE](LICENSE).
