# FirstBad on one page: each judging criterion and where to check it

FirstBad finds which release of a Python package broke something, which release fixed it, and whether the latest
release is still broken. It installs real PyPI releases and searches them with one test. Each run is one of three
verdicts: ok, bug or couldn't run. An OpenMinion agent can write that test from a bug report, and FirstBad checks the
agent's work against its own ledger.

Demo video (3 min): https://youtu.be/lvugLagvp0E

## Try it in 15 minutes, with no key

| Step | Do this | You should see |
| --- | --- | --- |
| 1 | `pip install firstbad` (Python 3.11+; [PyPI](https://pypi.org/project/firstbad/)) | `firstbad --help` lists `check`, `demo`, `report` |
| 2 | `firstbad demo` (2 to 11 minutes, mostly installs; faster with `uv`) | broke in 0.1.1 or earlier, fixed in 0.1.5, 7 of 28 releases tested; then the plain yes/no bisect wrongly blaming 0.1.0 |
| 3 | `firstbad check click --test examples/click_3458.py --symptom "is None inside convert" --from 8.0.0` from a clone | broke in 8.4.0, fixed in 8.4.1, 13 of 25 releases tested |
| 4 | `pip install -e ".[dev]"` then `python scripts/check.py` | ruff clean, 47 tests passed, offline |

The same demo runs on every push in [CI](../.github/workflows/ci.yml), and the job fails if its answer changes.

## Screening checks

| Check | Evidence |
| --- | --- |
| Source code | This repository, MIT. `src/firstbad/` (search, verdicts, environments, agent, inspector, report), `tests/` (47 offline tests) |
| Meaningful OpenMinion use | An `Agent` with four tools writes the test. `run_test` is `dangerous=True` and goes through `approval_callback`. `list_releases` is `READ_ONLY` and idempotent. The ledger is read from `metadata["tool_results"]`. A `subagent` with `output_type` reads the release notes. Budgets are set through OpenMinion's brain variables. See [README: How FirstBad uses the OpenMinion SDK](../README.md#how-firstbad-uses-the-openminion-sdk) |
| Real model runs | 14 runs of `firstbad report` with a real model on 16 Dec 2026, all logged, the wrong ones included: [EVIDENCE.md](EVIDENCE.md#real-model-runs) |
| Reproducibility | `firstbad demo` needs no key and gives the same answer on Linux and Windows; the tests run offline with a scripted fake model; CI runs both |
| More than a wrapper | The search, the three verdicts, per-release environments and the ledger checks are FirstBad's own. The model only writes the test, and FirstBad does not take its word for anything |

## Judging criteria

| Criterion (weight) | What FirstBad shows | Where |
| --- | --- | --- |
| Working functionality and useful outcome (25%) | A tool any Python developer can run today: answers "still broken?", "broke in", "fixed in" and "which versions to avoid" for any PyPI package. Correct on OpenMinion #251 and click#3458 with a written test | [README](../README.md), `firstbad demo`, `examples/click_3458.py` |
| Meaningful OpenMinion SDK usage (20%) | Agent with tools, approval gating for model-written code, read-only tools, the ledger from tool results, a typed subagent, budget variables | [README table](../README.md#how-firstbad-uses-the-openminion-sdk), [`agent.py`](../src/firstbad/agent.py) |
| Reproducibility and demo quality (20%) | No-key demo with a fixed expected answer, checked in CI on every push; offline tests; a fake OpenAI-compatible model for the agent tests; expected output in the README | [CI](../.github/workflows/ci.yml), [README: Try it](../README.md#try-it-with-no-key) |
| Building-block findings and improvement feedback (25%) | Ten SDK blocks tested and written up. Five rounds of real-model runs and a code review: eleven problems found and fixed in FirstBad. One OpenMinion finding with a script that reproduces it in seconds (`run_state` is `completed` for unfinished turns; the maintainer says this mapping is deliberate), a reviewed SDK PR, and feedback ranked by usefulness | [FIELD-REPORT.md](FIELD-REPORT.md) ("Building Blocks Tested", "What We Learned", "Bugs Found") |
| Relevance to Cortensor builder workflows (10%) | Builders on OpenMinion move between many fast releases (28 since 0.1.0). FirstBad tells them which release to pin when an upgrade breaks their agent, and the demo is about OpenMinion itself | `firstbad demo`, [FIELD-REPORT.md](FIELD-REPORT.md) |

## Honest limits

- With a real model, `report` was right on click#3458 in 2 of 2 runs, an easy case. On OpenMinion #251 it was not
  fully right in any of the 9 runs that reached the model, though one found the right fix release. The search is
  reliable; writing the test is the hard part for the model.
- Model-written tests run without inherited secrets and with an empty home folder, but not in a sandbox.
- The `run_state` finding is filed as [openminion#1207](https://github.com/openminion/openminion/issues/1207). The maintainer replied that the mapping is deliberate: run completion is not evidence that the work was accomplished, and the brain status is already in `result.metadata`. Our PR [openminion#1212](https://github.com/openminion/openminion/pull/1212) proposes `AgentRunResult.brain_status` as a convenience projection of that metadata; it is under review, and the public-field decision is the maintainer's. The unexplained 300 s stop is not filed, because we could not reproduce it.
