# Evidence

Every claim in the README and the field report, and where to check it. The real-model logs are in
[`evidence/real-model-2026-12-16/`](../evidence/real-model-2026-12-16/). Its `SUMMARY.md` was written during the runs,
and `EXPECTED.md` was written before round 5.

## Claims and proof

| Claim | Code | Check it with |
| --- | --- | --- |
| Three verdicts: ok, bug, couldn't run | [`verdict.py`](../src/firstbad/verdict.py) | `tests/test_verdict.py` |
| The search steps around releases that couldn't run, and gives a range when all of them between two answers couldn't | [`bisect.py`](../src/firstbad/bisect.py) | `tests/test_bisect.py` |
| A bug already seen is kept when the check limit is reached | `bisect.py` | `tests/test_bisect.py::test_bug_seen_before_the_limit_is_not_lost` |
| A plain yes/no bisect blames 0.1.0 for #251; FirstBad doesn't | [`cli.py`](../src/firstbad/cli.py), [`demos/openminion_251.py`](../src/firstbad/demos/openminion_251.py) | `firstbad demo`, and the CI demo job |
| Each release installs in its own cached environment | [`envs.py`](../src/firstbad/envs.py) | `firstbad demo` (28 OpenMinion releases) and the CI demo job |
| Tests get an empty home folder and no inherited secrets | [`runner.py`](../src/firstbad/runner.py) | `tests/test_runner.py::test_runner_hides_secrets_and_home` |
| The model's claim is not trusted; only the ledger counts | [`agent.py`](../src/firstbad/agent.py) | `tests/test_agent.py::test_model_claim_without_ledger_is_rejected` |
| A denied run never executes | `agent.py`, [`report_cmd.py`](../src/firstbad/report_cmd.py) | `tests/test_agent.py::test_denied_run_never_executes` |
| Tests that always fail, hide errors or lack their symptom are rejected | `agent.py` | `tests/test_agent.py` |
| A release-note quote is kept only if it is in the notes word for word | `agent.py` | `tests/test_agent.py::test_explain_keeps_only_exact_quotes` |
| `inspect_package` reaches only the package's own modules | [`inspector.py`](../src/firstbad/inspector.py) | `tests/test_runner.py::test_inspect_only_runs_the_packages_own_modules` |
| `report` works end to end with OpenMinion tool calls | `report_cmd.py` | `python scripts/e2e_fake_model.py OUT` (scripted model, real PyPI installs) |
| The click example finds broke in 8.4.0, fixed in 8.4.1 | [`examples/click_3458.py`](../examples/click_3458.py) | `firstbad check click --test examples/click_3458.py --symptom "is None inside convert" --from 8.0.0` |

## Keyless demo runs

| Where | Date | Time | Answer |
| --- | --- | --- | --- |
| Linux cloud sandbox, Python 3.11 | 16 Dec 2026 | about 60 s warm, 87 s cold | broke in 0.1.1 or earlier, fixed in 0.1.5, 7 of 28 releases tested |
| Windows 10, Python 3.13 | 16 Dec 2026 | 682 s, then 420 s | the same |
| Linux, Python 3.13 | 16 Dec 2026 | not timed | the same |
| GitHub Actions, Linux | every push | see the CI run | the same; the job fails if the answer changes |

## Real-model runs

Setup: Windows 10, Python 3.13.1, openminion 0.1.27, model `anthropic/claude-sonnet-5.5` through Nous Portal's
OpenAI-compatible API. Each command ran through a wrapper that loaded the key and replaced it with `[REDACTED]` if it
appeared. It appeared 0 times. Model requests are the `llm_calls` OpenMinion reports.

| Run (folder) | Round | Issue | Exit | Duration | Answer | Correct? |
| --- | --- | --- | --- | --- | --- | --- |
| `report-251` | 1 | #251 | 1 | 226 s | not reproduced | no answer |
| `report-251-run2` | 1 | #251 | 1 | 148 s | not reproduced | no answer |
| `report-251-fixed-blocked1`, `-blocked2`, `report-251-fixed-run2` | 2 | #251 | 2 | 2 to 3 s | GitHub rate limit; never reached the model | not counted |
| `report-251-fixed-run1` | 2 | #251 | 0 | 2,742 s | "No tested release showed the bug" | **wrong** |
| `report-251-fix2-run1` | 3 | #251 | 0 | 135 s | broke in 0.1.0 or earlier, still broken | **wrong** |
| `report-251-fix2-run2` | 3 | #251 | 1 | 122 s | token budget ran out | no answer |
| `report-251-final-run1` | 4 | #251 | 0 | 544 s | broke in 0.1.2, fixed in 0.1.5 | fix right, start wrong |
| `report-251-final-run2` | 4 | #251 | 1 | 234 s | not reproduced | no answer |
| `click-3458-run1` | 5 | click#3458 | 0 | 86 s | broke in 8.4.0, fixed in 8.4.1, quote verified | **right** |
| `click-3458-run2` | 5 | click#3458 | 0 | 69 s | broke in 8.4.0, fixed in 8.4.1; notes reader failed | **right** |
| `report-251-v4-run1` | 5 | #251 | 1 | 330 s | not reproduced; turn time limit | no answer |
| `report-251-v4-run2` | 5 | #251 | 1 | 177 s | not reproduced | no answer |

Totals: click#3458 was right in 2 of 2 runs. OpenMinion #251 was fully right in 0 of the 9 runs that reached the
model, and one more was half right. The drafted issue comments from the wrong runs are kept as evidence and must not
be posted.

What each round changed is in the [field report](FIELD-REPORT.md#the-real-model-runs-round-by-round). Those changes
are commits `3ddcd65` to `bc86ee4`, plus `6563389` and `0ca98ec`.

Request counts, where the report recorded them:

| Run | Test writer | Notes reader | Input tokens (writer) |
| --- | --- | --- | --- |
| `click-3458-run1` | 8 requests, 6 tool calls | 3 requests | 56,677 |
| `report-251-final-run1` | 10 requests, 9 tool calls | 3 requests | 96,465 |
| `report-251-fixed-run1` | 15 requests | not reached | not recorded |
