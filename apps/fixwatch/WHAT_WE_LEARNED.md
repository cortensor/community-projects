# What We Learned

These notes come from building Fixwatch on OpenMinion 0.1.27 (Windows 11, Python 3.12, local Ollama `qwen3:8b`) on 2026-12-15 and 2026-12-16. Each item names its evidence. Items that are already on OpenMinion's tracker say so, and none of them are claimed as new.

## About the backlog

1. "Awaiting release" usually means "awaiting published-package acceptance". The label goes on when a fix merges to `dev`, and the issue stays open until someone accepts the fix from a published package. In Linux CI run 49826767530, all 53 checked issues were FIXED in a released wheel and still labelled (earliest 0.1.12, 41 of them first in 0.1.24 to 0.1.26), and none still reproduced. Each check tests the accepted fix, so this does not mean every symptom in each title is gone (#478's title bug still reproduces). Evidence: `REPORT_GOLDEN.md`, `ACCEPTANCE.md`, `results/golden/`.
2. The accepted fix is often narrower than the issue title. For 8 of the 68 issues (#478, #526, #678, #779, #790, #968, #1005, #1133), a first-draft check tested the title bug. Those checks would have reported BUG forever, because the maintainer ruled that behaviour out of scope:
   - #678: the gate stays unwired on purpose, and the accepted fixes are #690 and #723.
   - #790: the 1200-character cap stays, and the accepted fix is the truncation facts from #802.
   - #968: `--demo run` keeps the configured provider, and the accepted fix is the help text from #983.
   - #478: the label tracks #796, a different defect found in the same thread.

   A second review of the 50 checks written by then found 23 more that tested a rejected or incomplete fix, or let a broad `except` decide the verdict. Once rewritten to the accepted fix, four first-fixed releases moved later: #474 from 0.1.18 to 0.1.25 (the async half waited on #833), #612 from 0.1.19 to 0.1.25 (#614 was judged incomplete), and #483 and #484 from 0.1.17 to 0.1.24 (#816 and #800 completed them). An early check gives an early FIXED. The matrix confirms all four: #474 and #612 give BUG through 0.1.24, #483 and #484 through 0.1.23.

   Lesson: write each check against the fix PR and the maintainer's last scope comment, not the title. Evidence: `STILL_REPRODUCES.md`.
3. `docs/` and `examples/` are in neither the wheel nor the sdist. 4 issues (#526, #779, #1005, #1133) have fixes that live only there, and a fifth (#1054) changed only docs and tests, so no installed package can show them. Their docs text is in the release tag (for example `docs/getting-started.md` L315-321 at `v0.1.27` for #1133). Fixwatch lists them as `FIX_NOT_IN_WHEEL` and keeps the old runtime checks for the first four in `checks/not_in_wheel/`. Evidence: `STILL_REPRODUCES.md`, `data/golden_skips.json`.
4. An exit code alone is not evidence. A Python crash exits 1, exactly like a check that found the bug. Fixwatch counts BUG only for exit 1 with a line that starts with `BUG:`, and FIXED only for exit 0 with a line that starts with `FIXED:`. 41 of the 53 golden checks also set `sys.excepthook` to exit 3. Matching only at the start of a line matters too: a substring match would read `DEBUG:` as `BUG:` and `UNFIXED:` as `FIXED:`. A blanket `except Exception` that prints a marker defeats the whole rule, so a check should catch only the exception the issue names. A review of the 50 golden checks we had at that point (53 now) found 23 with a wrong fix scope or an exception path that could decide the verdict, and all 23 were rewritten. Evidence: `fixwatch/runner.py` (`has_marker`, `classify`), `tests/`.
5. Hand-written checks did the work. The local extractor did not. On local `qwen3:8b` it proved 0 of the 6 issues it was tried on. The scripts crashed on names the model invented, and it kept them after seeing the real error. The accept rule (exit 1 with `BUG:` on the reported version) rejected every one. All 53 matrix checks are hand-written. Evidence: `data/extract_log.json`, `data/refusals.json`, `data/traces/`.
6. Closed fixes held. 21 bugs closed between 12 Oct and 11 Nov, each checked from its fix PR's tests, still show the fix on 0.1.27 and dev, so this sweep found no regressions. Evidence: `checks_closed/FINDINGS.md`.

## Actionable feedback for OpenMinion

1. Provider and turn timeouts are too short for local tool use, and they are separate. The Ollama provider defaults to 60 s (#898). `brain_turn_timeout_seconds: 300` is not extended by `Agent.run(timeout_seconds=...)` (#770). In one run the turn still ended with `TIMEOUT` with the provider timeout at 600 s. Suggestion: let `run(timeout_seconds=)` raise the turn budget, or name the turn limit in the error.
2. Structured output: the schema is not sent to the model (#853), and an `openminion: ` reply prefix breaks parsing (#1022). Once the JSON shape was spelled out in the instructions, a probe succeeded.
3. Tools plus `output_type` on a long prompt: the tool was never called, and `forced_tools` had no effect (#909, #724). Dropping `output_type` fixed it.
4. Thread follow-ups: `thread_id=` follow-ups returned the canned "could not safely update the task conditions" text as a normal reply (#804, #870, #1129). It should raise, or carry a status the caller can test.
5. There is no public memory write path (#1166), so verdict history lives in JSON files. Memory still runs implicitly when `memory_enabled` is on, and its notes leak across unrelated runs (see `BUG_REPORTS.md`).
6. Windows: SQLite `-shm` files keep temp dirs locked after a run, so the runner uses `ignore_cleanup_errors`. `openminion setup` is slow, so the #717 check uses `config init` instead.
7. Label hygiene: when the accepted scope differs from the title (item 2 above), a retitle or a one-line scope note on the issue would let anyone check the label from a wheel. For docs-only fixes, say that the acceptance point is the release tag, not the package.
8. Local provider defaults: Ollama's default context silently cut 109 of the 356 requests in Ollama's log during the 15 Dec extractor runs to 2,050 tokens, and OpenMinion can't set `num_ctx` (#725). The default `tool_call_strategy: fallback` hides tool argument schemas from the model. Both are written up in `BUG_REPORTS.md`.
9. A provider that raises the public `openminion.ProviderError` loses its code and details: an `AUTH_ERROR` with a `request_id` comes back as a generic `PROVIDER_ERROR` and the call is retried 9 times. Built-in providers raise the internal `LLMCtlError`, which keeps the code, so this hits provider plugins and in-process providers. The cause is the `except Exception` branch of the provider round trip in `modules/llm/runtime/flow.py`; mapping a `ProviderError`'s code there like the `LLMCtlError` branch would fix it. Found by a building-block probe on 0.1.20, 0.1.24 and 0.1.27 with the echo provider. No upstream issue found. Evidence: `BUG_REPORTS.md` report 4.
10. Tool results are cut at 16 list items (`TOOL_MESSAGE_SEQUENCE_LIMIT`) with only a `...[20 more item(s)]` marker in the model's view, and the tool author can't see or change the limit. The summarize agent copied the marker into its draft and left out 20 of 36 issues until `list_issues` was changed to return 12 per page. Related: #790 (the 1,200-character string cap). Evidence: `BUG_REPORTS.md` report 5, `fixwatch/summarize.py`.
11. A run whose approved `dangerous=True` tool succeeded can still end with `closure judgment unavailable; turn marked unverified and stopped` as its reply. A caller that trusts the reply would retry and repeat the side effect. Fixwatch takes the outcome from the recorded tool call and its own fact checker instead. Evidence: `BUG_REPORTS.md` report 6, `data/summarize_log.json` (`reply_tail`).

## What we would do next

- Re-run on each release. Only the new column runs.
- Run `fixwatch extract` on all 68 issues and report `fixwatch agree` (verdict and first-fixed-release agreement with the golden checks).
- Add a Portal provider run if a key is granted.
- Done on 2026-12-16: the per-issue evidence went upstream as one consolidated report, [openminion/openminion#1217](https://github.com/openminion/openminion/issues/1217). Next: follow up there as releases and thread verifications change.
