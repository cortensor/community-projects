# Project Status

- **Version**: `0.1.0`
- **Status**: Submission candidate for Cortensor Hackathon #5
- **OpenMinion SDK Tested**: `openminion==0.1.27`
- Run `python -m pytest -q` for the current test count and results. The suite covers CLI evidence, batch recovery, SDK transport, timeline, dashboard, queue and replay.
- **CI**: GitHub Actions workflow (`.github/workflows/ci.yml`) runs pytest and offline evidence checks on Ubuntu and Windows
- **Live Model Verification**: Verified end-to-end on both contested (`Feel-ix-343/markdown-oxide #274` -> `SKIP`) and uncontested (`Feel-ix-343/markdown-oxide #541` -> `GO`) live GitHub issues with `Verdict Source: LLM (Parsed JSON)`.

The [updated demo](https://youtu.be/QD_oBjQeXTE) shows 53 passing tests, the live input workflow, three recorded decisions and offline review. The array comparison uses fixed responses. [OpenMinion #1218](https://github.com/openminion/openminion/issues/1218) tracks the SDK behavior separately.

## Following an issue to its discussion

The [workflow captures](examples/workflow) used OpenMinion 0.1.27 with `cn:hy4flash-free` on December 18. Each issue ran in a separate working directory. We fetched the timeline after inference. For issues with comments we attached numeric discussion pointers in a separate read after confirming the saved GitHub fields still matched. Comment text and links were outside the model prompt.

| Issue | Observation | What to check |
|---|---|---|
| [Cortensor installer #73](examples/workflow/issue-73.json) | Closed with no assignee or comments. The model returned SKIP. | Read the resolution before considering similar work. The model's proposed queue field is unverified. |
| [OpenMinion #1256](examples/workflow/issue-1256.json) | One assignee and an invitation to a named reporter. | In separate temporary homes with no stdin, `openminion setup --json` exited 2 without valid JSON. Adding `--list-providers` produced valid JSON and exit 0. Neither run created files in its temporary home. |
| [OpenMinion #1245](examples/workflow/issue-1245.json) | Two assignees and zero claim signals. | The assignee's comment identifies the contributor. The timeline independently links open PR #1246. A second branch could duplicate work. |
| [OpenMinion #555](examples/workflow/issue-555.json) | A separate manual retry completed after two SDK turns. The 19 comments put the issue in HIGH competition. | The model returned SKIP. Follow the assignee's comment and the later response separately to understand ongoing work. |

The first #555 execution raised `TurnTimeoutError`. No verdict was saved for it. A timeout produces a CLI error object and exit code 2. A batch marks the affected issue for manual review. The app does not automatically repeat a timed-out model request.

## Testing the model suggestions

On December 18 we asked for a technical check naming an input to vary and an outcome to compare. Each new call used OpenMinion 0.1.27 and `cn:hy4flash-free` in a fresh working directory. All four completed in one SDK turn with NEEDS_INFO. Each issue had one assignee. No new timeline was requested. The dashboard keeps these comparisons separate from the chronological queue. Run `python verify.py` to include these four separate samples.

| Model response | Earlier suggestion | Revised suggestion and independent SDK observation |
|---|---|---|
| [#1268](examples/suggestions/issue-1268.json) | [Check ownership](examples/assigned/issue-1268.json) | Compare complete and truncated lists. A failure at position 300 was visible. At 301 the result was success with truncation flagged. |
| [#1269](examples/suggestions/issue-1269.json) | [Confirm assignment](examples/assigned/issue-1269.json) | The proposed omitted vs empty list comparison failed to distinguish results. Both give pending. Naming the passing test gives success only when no real pending status remains. |
| [#1270](examples/suggestions/issue-1270.json) | [Try omitting the summary](examples/assigned/issue-1270.json) | Compare both cases. Without a summary the same approved PR reappears. With a summary it stays out of the next poll. |
| [#1262](examples/suggestions/issue-1262.json) | No baseline | Compare list tool availability. Listing both PRs keeps them open. An unavailable tool marks both closed, just like a successful empty result. |

These are separate live model calls with [local SDK controls](examples/pr-review-checks.txt). We kept the flawed suggestion unchanged. The controls use synthetic data and run independently of the model. Timing, sampling and retry paths can differ. The sample is too small to estimate accuracy or attribute every change to the prompt.

## December 18 contributor queue (UTC+8)

The [queue](examples/queue.html) combines the original snapshots with new live captures. The model classified public GitHub snapshots through OpenMinion 0.1.27 and the local gateway configured for `cn:hy4flash-free`. Each CLI execution used a fresh working directory. The queue compares these files offline. It preserves the model verdict separately from label-based routing. No inference is required to inspect the evidence.

| Issue | SDK turns | Seconds | Replay outcome | Final SDK run |
|---|---:|---:|---|---|
| #1236 | 2 | 113.42 | Excluded (fallback) | `868f52c4d6cb40599b81d0bb9756cefa` |
| [#1269](examples/queue/issue-1269.json) | 2 | 77.04 | GO | `6ca3d738171f478992521471e01ed785` |
| [#875](examples/queue/issue-875.json) | 1 | 57.06 | NEEDS_INFO | `aaac91efc0ca41618375c3d1d24c55e4` |
| [#1236](examples/queue/issue-1236.json) | 1 | 65.66 | NEEDS_INFO | `6a5f5dc735da4a9ea5d5d3036f6545f6` |
| [#1268](examples/queue/issue-1268.json) | 1 | 43.4 | GO | `d487931f84d74658b3539feaa2a668b3` |
| [#1270](examples/queue/issue-1270.json) | 2 | 96.28 | GO | `2b2e71412aaa4adba247ccf08b5adbd0` |
| [#1268 assigned](examples/assigned/issue-1268.json) | 2 | 87.78 | NEEDS_INFO | `865c7c5b23e0414c9e6f1dbaaebe0c11` |
| [#1269 assigned](examples/assigned/issue-1269.json) | 2 | 101.7 | NEEDS_INFO | `d459072f2f034543b629ca9474bde8f8` |
| [#1270 assigned](examples/assigned/issue-1270.json) | 1 | 53.12 | NEEDS_INFO | `4ef81ce6bd354f2384ee178be71b59dc` |

Around 12:58 UTC+8 on December 18, a maintainer took ownership of #1268–#1270. We ran one fresh batch with PR checks after assignment. In all three pairs, the title, state, comment count and claim count stayed fixed. The model saw the assignee count change from zero to one. The host separately read the maintainer investigation label and checked the timeline. Zero same-repository PR mentions appeared in either set. These are observations from two collection windows, with prompts that can differ on retry. They do not isolate model causality. The new #1268 and #1269 summaries give coordination advice but omit the CI reproductions. The queue supplies a separate offline command for the fixture.

The first #1236 execution returned a request to restate task conditions after two attempts. The rule fallback is excluded from model results. A separate execution completed on its first turn. This refresh changed the recommendation after a maintainer was assigned. The retry prompt now restates the evidence in compact JSON. The original #1270 response recommends confirming ownership but supplies no code-level reproduction. The new answer suggests checking whether an unchanged approved PR requeues when its summary is absent. These examples do not measure accuracy or establish whether the retry change improves success rates.

## Separate overlap check on December 18 (UTC+8)

The initial markdown-oxide #418 batch returned a manual-review result with a ValueError and no ranked output. That run is excluded. The batch now records the failure stage for future diagnoses. A separate CLI execution produced a verified GO in two SDK turns (74.73 seconds). A later GitHub timeline read found an open PR referencing the issue. The application changed the action to Coordinate without modifying the model result. The [combined record](examples/overlap/issue-418.json) contains both timestamps. The model saw the issue title and counts. It did not discover or assess the PR itself.

## Batch recovery check

On December 18 (UTC+8), we disabled model execution in the test harness and refreshed the saved #418 snapshot against public GitHub data. The unchanged issue retained its original run ID. The refreshed timeline still showed PR #609 open and the queue returned Coordinate. Offline tests simulate a timeout after inference and verify that changes to ownership, labels, title, state, comment count or update time invalidate reuse.

## CLI and replay agreement

An offline control using OpenMinion 0.1.27's RuntimeTurnResult.as_payload exposed a gap in our application. With a valid report but no run ID or final state, the CLI previously returned verified while offline replay rejected the record. Both paths now require a completed turn with a nonblank SDK run ID. The message ID alone is insufficient. A raw JSON response with two conflicting verdict fields also fails validation, even when its last value agrees with the local rules. A transport that has already converted JSON to a dictionary cannot preserve duplicate keys.

Run `python -m pytest tests/test_cli_evidence.py -q` for the fixed-response controls, including a clarification, missing metadata and console output. These cases exercise the host contract and do not represent additional live model runs or an upstream bug claim.

## Reliability notes

An additional run against both issues returned a task clarification beginning with `default: I could not safely update the task conditions`. After the retry, both results were marked RULE_FALLBACK. They are excluded from the model success examples. HTTP 200 alone does not establish a valid verdict.

Each new attempt now supplies a fresh session ID and a complete issue snapshot. This isolates unrelated tasks. The parser accepts the default console prefix while still requiring valid JSON and a matching repository and issue number. Offline contract tests cover session separation, the prefix and a rejected reply.

## December 17 live checks

We used Python 3.12.10, OpenMinion 0.1.27, Pydantic 2.12.5 and a local OpenAI-compatible gateway configured for `cn:hy4flash-free`. Each CLI process used a fresh working directory. The host fetched public GitHub data and passed the title, state and counts to APIRuntime. Model responses were checked against the issue identity and the local rubric.

| OpenMinion issue | Attempts | HTTP 200 chat responses | Elapsed | Final result |
|---|---:|---:|---:|---|
| [1218](examples/issue-1218.json) | 2 | 4 | 121.78 s | NEEDS_INFO |
| [1236](examples/issue-1236.json) | 1 | 2 | 41.94 s | GO |
| [327](examples/issue-327.json) | 1 | 2 | 47.45 s | SKIP |

These counts come from the three captured executions. One SDK turn can involve multiple HTTP requests. The first turn for #1218 completed but did not yield an accepted report. Both run IDs are retained. Only the final reply is stored. These checks illustrate three decisions and do not establish a general provider success rate.

The earlier comment-only rule returned GO on #1218 despite an existing assignee. The revised rule treats any assignment or visible competition signal as at least MEDIUM. A closed state still overrides the competition level. PR URLs in comments are leads for review. These earlier runs used comments and assignees only. The later timeline option checks up to five pages.
