# Claims and their evidence

Every statement Tallyman makes in its README, board and reports, with how strongly it is backed.

- **REPRODUCIBLE**: anyone can re-run it from this repository without a model or a key.
- **RECORDED**: produced by a model-backed run; the run's artefacts are committed, and the deterministic part
  can be replayed.
- **MEASURED**: an outside measurement (an account balance, a wall-clock time), not reproducible from the repository.
- **REVIEWED**: a human judgement recorded next to the evidence it is about.
- **MODELED**: an estimate, not a measurement.
- **NOT CLAIMED**: listed so nobody reads it into the results.

| Claim | Tier | Evidence | Reproduce |
|---|---|---|---|
| An issue's fix is contained in a given published release | REPRODUCIBLE | `results/<n>/case.json` (merge SHAs, first release per PR) | `git merge-base --is-ancestor <sha> v<version>` on a clone of openminion |
| A verdict follows from the two runs | REPRODUCIBLE | `results/<n>/verdict.json`, rules in `src/tallyman/verdict.py`, `tests/test_verdict.py` | `tallyman replay <n>` |
| The probe ran against the official wheel, unmodified | REPRODUCIBLE | wheel SHA256 from PyPI and the RECORD check count in `verdict.json` | `tallyman replay <n>` provisions the wheel again |
| The probe was written by an OpenMinion agent from the acceptance note | RECORDED | `results/<n>/diagnostics.json`: attempts, run ids, session ids, per-purpose call counts, trial tables, approval decisions; `results/<n>/trials/` | `tallyman verify <n> --fresh` (needs a model key; a new run writes a new probe) |
| Model-backed checks exercise the SDK end to end | RECORDED | checks with scope `provider-scripted` talk to a local scripted endpoint | `tallyman replay <n>` |
| Backtest against the maintainer's decisions (small, mostly timed out; reported as a limitation) | RECORDED | `results/eval/eval.json` and `results/eval/<n>/` | `TALLYMAN_RESULTS=results/eval tallyman sweep <ids>` (needs a model key) |
| No `REJECTED` verdict survived review | REVIEWED | `results/<n>/review.json` for every `REJECTED` issue, bound to the probe's sha256 | read the review and the probe; `tallyman replay <n>` |
| Cortensor Portal: single requests and native tool calls work for gemma4 and oss-20b; no full agent turn finished | RECORDED | `results/portal/pilot.json`, `results/portal/summary.json`, gateway request ids in WHAT_WE_LEARNED §10 | `tallyman init --preset cortensor-portal --model gemma4`, `tallyman verify 857` (needs a Portal key) |
| Total model spend | MEASURED | `results/spend.json`: provider balance before and after all runs | — |
| Token counts | RECORDED | `diagnostics.json` per issue (completed attempts only; attempts cut off by a deadline are not counted) | — |
| OpenMinion findings (new reports #1224, #1225, #1226, #1292) | REPRODUCIBLE | `repro/storage_path_absolute.py`, `repro/power_user_scope.py`, `repro/mcp_stdio_windows.py` (Windows), `repro/mcp_stdio_systemroot_windows.py` (Windows, with the #1291 change) | run the scripts with `openminion==0.1.26` or `0.1.27` |
| The #1224 fix: OpenMinion's `tests/mcp` on Windows goes from 44 failed + 3 errors to 394 passed + 1 failed | RECORDED | draft PR openminion#1291 (validation section) | `pytest tests/mcp` on Windows with and without the PR |
| A fix that changes no file shipped in the wheel is not verifiable on the wheel | REPRODUCIBLE | the fix's file list (`git diff --name-only <merge>^1 <merge>`), rule `releases.files_outside_wheel`, `tests/test_releases.py` | `tallyman verify <n>` (no model call for such issues) |
| A check that only identifies the release is not evidence | REPRODUCIBLE | rule `verdict.identifies_release_only`, `tests/test_verdict.py`; #779, #915, #1051 | `tallyman redecide` |
| 24 of 25 accepted probes still pass on 0.1.27; #941 c12 is flaky, not a regression | REPRODUCIBLE / REVIEWED | `results/regress-0.1.27.json`, `results/<n>/regress-0.1.27.json`, `results/941/regress-0.1.27-review.json` | `tallyman regress 0.1.27` |
| OpenMinion findings already tracked upstream | RECORDED | issue numbers cited in `WHAT_WE_LEARNED.md`; our own run data in `diagnostics.json` | — |

## Not claimed

- That an `ACCEPTED` issue should be closed. The report is evidence for the maintainer, who decides.
- That a probe covers everything the acceptance note asks. Each check's claim is shown next to the note; items that
  need another environment are listed as `env-missing`.
- Live-provider behaviour. Model-backed checks use a scripted endpoint.
- Container-grade isolation of probes, or isolation from the network beyond the scrubbed environment.
- macOS results. The two platforms are Windows 11 and Linux under WSL.
