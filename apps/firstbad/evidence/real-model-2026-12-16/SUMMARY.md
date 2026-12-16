# FirstBad real-model evidence

**pallets/click#3458 (an easy case): 2 of 2 real-model runs gave the correct broke-in and fixed-in releases.**
**OpenMinion/openminion#251: 0 of 9 runs that reached the model gave a fully correct answer.** The best,
`report-251-final-run1`, found the right fix release (0.1.5) but a wrong start release. The keyless demo on #251
succeeded (exit code 0).

| Attempt | Code | Exit | Outcome |
| --- | --- | --- | --- |
| `report-251` | original | 1 | bug not reproduced, no answer |
| `report-251-run2` | original | 1 | bug not reproduced, no answer |
| `report-251-fixed-blocked1`, `-blocked2` | with `fix.patch` | 2 | never reached the model: GitHub rate limit |
| `report-251-fixed-run1` | with `fix.patch` | 0 | bug reproduced on 0.1.4, but the **final answer is wrong** |
| `report-251-fixed-run2` | with `fix.patch` | 2 | never reached the model: GitHub rate limit |
| `report-251-fix2-run1` | with `fix2.patch` | 0 | **false answer**: accepted a test that always fails |
| `report-251-fix2-run2` | with `fix2.patch` | 1 | bug not reproduced, no answer |
| `report-251-final-run1` | with `fix3.patch` | 0 | **partly right**: fixed in 0.1.5 is right, broke in 0.1.2 is wrong |
| `report-251-final-run2` | with `fix3.patch` | 1 | bug not reproduced, no answer |
| `click-3458-run1` | with `fix4.patch` | 0 | **correct**, with a changelog quote (first line of the entry only) |
| `click-3458-run2` | with `fix4.patch` | 0 | **correct**; changelog reader failed |
| `report-251-v4-run1` | with `fix4.patch` | 1 | bug not reproduced, no answer |
| `report-251-v4-run2` | with `fix4.patch` | 1 | bug not reproduced, no answer |

The first sections cover the original code. The runs with the fixes are at the end.

Setup: FirstBad commit `5522aae`, openminion 0.1.27, Python 3.13.1, Windows 10. Model provider: Nous Portal
(`https://inference-api.nousresearch.com/v1`). The model name below is the configured one.

## Real-model runs, original code

Command: `python -m firstbad report https://github.com/OpenMinion/openminion/issues/251 --package openminion --reported 0.1.4 --yes --config <folder>\om\.openminion\agents.json --out <out>`

| | Run 1 (`report-251`) | Run 2 (`report-251-run2`) |
| --- | --- | --- |
| Started (UTC) | 2026-12-16 00:39:48 | 2026-12-16 00:43:43 |
| Ended (UTC) | 2026-12-16 00:43:34 | 2026-12-16 00:46:10 |
| Duration | 226.2 s | 147.9 s |
| Model | anthropic/claude-sonnet-5.5 | anthropic/claude-sonnet-5.5 |
| Exit code | 1 | 1 |
| Broke in / fixed in / affected range | none given | none given |
| Releases tested by the search | 0 (never started) | 0 (never started) |
| Releases the agent tried while writing the test | 0.1.4, 0.1.27 | 0.1.4 |
| Test versions saved | 3 | 4 (a 5th was rejected: `no writes left`) |
| Number of model requests | not shown | not shown |
| Changelog quote verified | no: that step was never reached | no: that step was never reached |

Both runs ended with:

> Couldn't reproduce the report: the ledger has no run of the final test that showed the bug on 0.1.4.

### Errors seen (from the ledgers)

Run 1:
- 0.1.4, test versions 1 and 3: `sqlite3.IntegrityError: UNIQUE constraint failed: messages.session_id, messages.append_seq`
- 0.1.27, version 1: `openminion.modules.llm.providers.contracts.ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: Your API key is invalid, blocked or out of funds. ...` (shortened here; more in `ledger.json`)
- 0.1.4 and 0.1.27, version 2: `AttributeError: 'ProactorEventLoop' object has no attribute '_ssock'`
- 0.1.27, version 3: `test passed`
- Last call: `no runs left`

Run 2:
- 0.1.4, version 1: `test passed`, although the demo shows the bug on this release. Its output included: `storage.schema_drift_detected: storage schema drift detected (database=%USERPROFILE%\firstbad-run\om\.openminion\state\openminion.db, expected_head=11, observed_head=16, findings=5)`
- 0.1.4, version 2: `sqlite3.IntegrityError: UNIQUE constraint failed: messages.session_id, messages.append_seq`
- 0.1.4, version 3: `openminion.base.config.manager.ConfigManagerError: config file not found: %USERPROFILE%\AppData\Local\Temp\firstbad-e2_zy6df\tmpesj6a0xc\.openminion\agents.json`
- 0.1.4, version 4 (a probe that only prints help text), run twice: `failed, but not with the reported symptom (AssertionError: ...`

### Other things to note

- The agent said its work was unfinished in both runs ("this is partial" / "Result: not completed."). FirstBad does
  not save the agent's run state on this failure path, so whether OpenMinion called these runs "completed" is unknown.
- No timeouts were reported.
- Only the last saved test of each run is kept (`agent/firstbad_test.py`).
- Run 2 reused environments installed by the demo and run 1, so the durations leave out most install time.

## Diagnostic (not one of the two runs)

`runner.py` passes its whole environment to the tests, including `OPENMINION_HOME` and the API key. The tests
therefore shared the live agent's config and database; the run 2 schema-drift line shows that database path.

Run 1's final test was rerun by hand on openminion 0.1.4, with no model, a fresh `OPENMINION_HOME` and a dummy key.
It reproduced the bug:

> AssertionError: provider connection failure returned as run_state=completed with error message as answer: openminion: The configured model provider failed before it could return a decision (openai request failed: [Errno 111] Connection refused). Please ret

So this test works once it has its own home folder. FirstBad would still have rejected it: the symptom phrase the
model declared does not appear in its assertion message, and `verdict.py` requires that.
This diagnostic covers run 1's final test only. It does not show that a full run would succeed.

## Keyless demo (`demo`)

- Started 2026-12-16 00:28:18 UTC, 682.4 s, exit code 0. No model is used.
- Broke in: 0.1.1 or earlier (no older release showed a result). Fixed in: 0.1.5. Affected: `>=0.1.1,<0.1.5`.
- Still broken on latest: no (0.1.27). 7 of 28 releases tested.
- 0.1.0 couldn't run the test: `TypeError: Agent.__init__() got an unexpected keyword argument 'config_path'`
- The plain yes/no bisect counted 0.1.0 as the bug; FirstBad did not.
- `console-run-info.json` lists the configured model for every command, including this one.

## How the logs were made

Each command ran through a small wrapper that loaded the key, replaced it with `[REDACTED]` if it appeared, and
wrote `console.txt` and `console-run-info.json`. The key appeared 0 times in the output of every command.

## Real-model runs with the fixes

`fix.patch` (uncommitted, on top of `5522aae`) gives each test an empty home folder, passes only basic system
variables to it (no API key), and makes `write_test` reject a test that lacks its symptom phrase. Lint passes;
38 of 39 tests pass. `test_approver_policy` also failed before the patch: it opens `/dev/null`, which Windows lacks.
`report-251-fixed-blocked1` and `-blocked2` were renamed from `-run1` and `-run2` after they were blocked, so the
`--out` path in their logs shows the old names.

| | `fixed-blocked1` | `fixed-blocked2` | `fixed-run1` | `fixed-run2` |
| --- | --- | --- | --- | --- |
| Started (UTC, 2026-12-16) | 01:03:42 | 01:03:46 | 01:04:07 | 01:49:50 |
| Duration | 3.1 s | 2.2 s | 2742.1 s | 2.5 s |
| Configured model | anthropic/claude-sonnet-5.5 | same | same | same |
| Exit code | 2 | 2 | 0 | 2 |
| Broke in / fixed in / affected range | none | none | none given | none |
| Releases tested | 0 | 0 | 40 of 57 | 0 |
| Model requests | none made | none made | 15 (`llm_calls`, test-writing agent) | none made |
| Changelog quote verified | not reached | not reached | no: no boundary found, so step skipped | not reached |

The three blocked attempts printed: `Couldn't read the report: HTTP Error 403: rate limit exceeded`
(GitHub's anonymous API limit, 60 requests an hour). What used up the limit was not established.

### What happened in `fixed-run1`

- The agent's test showed the bug on 0.1.4, and FirstBad accepted it after 4 saved or rejected versions.
- FirstBad then answered: `No tested release showed the bug (latest tested: 0.1.27).` **This is wrong**: the same
  report lists 0.1.4 as `bug`. The drafted `issue-comment.md` repeats it and must not be posted.
- The JSON report contradicts itself: `"bug_found": false`, but `"still_broken": true` with `"latest": "0.1.4"`.
- Verdicts: 1 bug (0.1.4), 39 can't run, 0 ok. Note printed: `Stopped after 40 checks (the limit).`
- Agent run state: `completed`.

Causes:
1. The test does not catch `ProviderError`, the correct behaviour on fixed releases, so 0.1.5 to 0.1.27 counted as
   can't run. The agent saw this on 0.1.27 and sent another version, but got `no writes left`. Two of its 4 writes
   were probes and one was used up by the new symptom check.
2. `bisect.py` sets `bug_found` only after looking for the oldest release that runs. The 40-check limit was hit
   during that step, so the bug already seen was dropped from the answer.
3. `report` searched from 0.0.1 (57 releases). The demo starts at 0.1.0 (28 releases).

## Second round of fixes

`fix2.patch` (uncommitted, on top of `5522aae`, includes `fix.patch`): a bug already seen is kept when the check
limit is hit; "still broken" is unknown if the newest releases can't run the test; rejected tests don't use up a
write (limit 6); the model may run tests 8 times, up from 6; the instructions say to catch a correct error and to
try the latest release. Lint passes; 41 of 42 tests pass (the same `/dev/null` failure).

**Command change:** these two runs add `--from 0.1.0`, so they search 28 releases instead of 57.

| | `report-251-fix2-run1` | `report-251-fix2-run2` |
| --- | --- | --- |
| Started (UTC) | 2026-12-16 02:04:56 | 2026-12-16 02:07:12 |
| Duration | 134.7 s | 122.4 s |
| Configured model | anthropic/claude-sonnet-5.5 | anthropic/claude-sonnet-5.5 |
| Exit code | 0 | 1 |
| Broke in | `0.1.0 or earlier` (**false**) | none given |
| Fixed in | none given | none given |
| Affected range | `>=0.1.0` (**false**) | none given |
| Still broken on latest | `yes (0.1.27)` (**false**) | none given |
| Releases tested | 2 of 28 | 0 (search never started) |
| Model requests | 15 (`llm_calls`, test-writing agent) | not shown |
| Changelog quote verified | no: no boundary found, so step skipped | not reached |

### `fix2-run1`: a false answer with exit code 0

The final test never calls the agent. It prints `openminion setup --help` and then always runs
`raise AssertionError("provider failure returned as completed answer | " + ...)`. It fails on every release, so
FirstBad reported the bug on 0.1.4, 0.1.27 and 0.1.0. The model was using the test to look at the package, with the
symptom phrase included. FirstBad only checks that the test fails with the phrase on the reported release, so it
accepted this. The new symptom check makes this more likely, because probes must now contain the phrase too.
The agent run state was `completed`. The drafted `issue-comment.md` is false and must not be posted.

### `fix2-run2`

- Version 1 gave `ok` on 0.1.4 and `bug` on 0.1.27, the opposite of the demo.
- The final test is another probe that always raises. It was not run on 0.1.4, so FirstBad rejected it.
- Agent said: `I couldn't continue safely because the decision context exceeded the available token budget for this turn.`

## Demo with the second round of fixes (`demo-fix2`)

Started 2026-12-16 01:53:51 UTC, 420.3 s, exit code 0. Same answer as the first demo: broke in 0.1.1 or earlier,
fixed in 0.1.5, affected `>=0.1.1,<0.1.5`, 7 of 28 releases tested.

## Final two runs

`fix3.patch` (uncommitted, on top of `5522aae`, includes the earlier patches): adds an `inspect_package` tool
(10 uses), rejects tests that plainly always fail, reports "unconfirmed" if a model-written test never passes, and
raises the agent's token limit from 100,000 to 300,000. Lint passes; 44 of 45 tests pass (the same `/dev/null`
failure). Command: the same as the second round, with `--from 0.1.0`. It was decided beforehand to do exactly two
runs and report both.

| | `report-251-final-run1` | `report-251-final-run2` |
| --- | --- | --- |
| Started (UTC) | 2026-12-16 02:16:09 | 2026-12-16 02:25:13 |
| Duration | 543.5 s | 233.6 s |
| Configured model | anthropic/claude-sonnet-5.5 | anthropic/claude-sonnet-5.5 |
| Exit code | 0 | 1 |
| Broke in | 0.1.2 (**wrong**) | none given |
| Fixed in | 0.1.5 (matches the demo) | none given |
| Affected range | `>=0.1.2,<0.1.5` (**wrong start**) | none given |
| Still broken on latest | no (0.1.27) (matches the demo) | none given |
| Releases tested | 9 of 28 | 0 (search never started) |
| Model requests | 13 (`llm_calls`: 10 test writer, 3 changelog reader) | not shown |
| Changelog quote verified | no: the reader gave no quote | not reached |

### `final-run1`

- The test checks the reported behaviour and reproduced the bug on 0.1.4 with its first version.
- It treats any exception as correct. Run by hand, it passed on 0.1.0 because of
  `TypeError: Agent.__init__() got an unexpected keyword argument 'config_path'` and on 0.1.1 because of
  `TypeError: Agent.run() got an unexpected keyword argument 'timeout_seconds'`. Neither release reached the bug.
  The demo's test does run on 0.1.1 and shows the bug there.
- The drafted `issue-comment.md` has the wrong range and must not be posted as it is.
- Changelog reader: `The input doesn't say which behaviour or bug the test covered, so no release-note line can be
  tied to it; tell me the failing behaviour and I can pick the matching line.` FirstBad tells it only that "the bug
  stopped happening", not what the bug is.
- Agent run state: `completed`.

### `final-run2`

- Used all 10 inspections and all 4 writes. Version 1 gave `ok` on 0.1.4; the others couldn't run there:
  `UnknownProfileError: multi-agent config requires explicit 'default_agent' ...` and, twice,
  `RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)`.
- It wrote its own config by hand instead of creating one with the package's setup command.
- Agent said: `I couldn't finish this task, and the saved test is flawed.`

## Fourth round: two issues, two runs each

`fix4.patch` (uncommitted, on top of `5522aae`, includes the earlier patches): rejects tests that catch every error
and never re-raise, tells the changelog reader what the bug is, and tells the model to create configs with the
package's own commands. Lint passes; 45 of 46 tests pass (the same `/dev/null` failure). `EXPECTED.md` was written
before these runs. Model configured: anthropic/claude-sonnet-5.5.

| | `click-3458-run1` | `click-3458-run2` | `report-251-v4-run1` | `report-251-v4-run2` |
| --- | --- | --- | --- | --- |
| Started (UTC, 2026-12-16) | 02:33:35 | 02:35:02 | 02:36:11 | 02:41:41 |
| Duration | 86.1 s | 68.5 s | 329.5 s | 176.6 s |
| Exit code | 0 | 0 | 1 | 1 |
| Broke in | 8.4.0 | 8.4.0 | none given | none given |
| Fixed in | 8.4.1 | 8.4.1 | none given | none given |
| Affected range | `>=8.4.0,<8.4.1` | `>=8.4.0,<8.4.1` | none given | none given |
| Expected | same | same | fixed in 0.1.5 | fixed in 0.1.5 |
| Releases tested | 14 of 25 | 14 of 25 | 0 (search never started) | 0 (search never started) |
| Model requests (`llm_calls`) | 11 (8 test writer, 3 changelog reader) | 6 (test writer; reader's not shown) | not shown | not shown |
| Changelog quote verified | yes, but cut short | no: reader failed | not reached | not reached |

Command: `python -m firstbad report <issue URL> --package <package> --reported <8.4.0 or 0.1.4> --from <8.0.0 or 0.1.0> --yes --config ... --out ...`

### click#3458

- Both final tests were read by hand: they check the value `get_parameter_source()` returns, and they can pass.
- This is an easy case. The issue includes a full script and names a good (8.3.3) and a bad (8.4.0) release.
- 8.0.0 to 8.0.4 couldn't run the tests (`AttributeError: 'function' object has no attribute 'main'`), because the
  tests use `@click.command` without brackets. They were not counted.
- Run 1's quote is only the first line of a wrapped entry: ``- `get_parameter_source()` is available during eager callbacks and type``
- Run 2: `changelog reader failed: AgentOutputValidationError: Reply did not validate against ChangeReason: 2 validation errors for ChangeReason`

### openminion#251

- In both runs the model again wrote an OpenMinion config from scratch, despite the new instruction. On 0.1.4 both
  tests stopped with `RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)`.
- Both used all 10 inspections before writing a test, then ran one saved version on other releases instead of fixing it.
- Run 1 said: `Stopped: turn time limit reached (300s/300s).`
- FirstBad gave no false answer in either run.

## Commits

After all the runs, the changes were committed as 9 commits on the branch `real-model-fixes` (`3ddcd65` to `bc86ee4`,
on top of `5522aae`). The same commits are in `commits/` as patches for `git am`. The "uncommitted" notes above
describe the state when each run was made. The branch matches the code used in the fourth round (`fix4.patch`) except
for one test file: `tests/test_report_cmd.py` now uses `os.devnull` instead of `/dev/null`. With that, lint and all
46 tests pass on Windows. `fix.patch` to `fix4.patch` are cumulative snapshots; use `commits/` or the branch instead.
