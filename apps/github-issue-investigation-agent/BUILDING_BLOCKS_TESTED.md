# Building Blocks Tested

## Two new live runs in the video

The [redacted run summary](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/run-summary.json) records SDK and transport counters, tool actions, source reads, test results, cleanup, and independent grades. The video shows the live event monitor and summarizes the supporting evidence.

| Observation | Pagination | CSV |
| --- | ---: | ---: |
| OpenMinion requests prepared and encoded | 8 | 6 |
| DeepSeek requests sent and confirmed | 8 | 6 |
| Source reads | 3 | 2 |
| Registered test groups executed | 2 | 1 |
| Container executions released | 4 of 4 | 4 of 4 |
| Agent time, excluding recording setup and grading wait | 22.875 s | 21.344 s |
| Independent result | Localized | Localized |

**Pagination.** Both `pagination_repro` (2 tests) and `adapter_pagination` (5 tests) completed with exit code 1. The agent cited the client and service lines that explain the 422. A citation to only one side fails the grading rule.

**CSV.** `adapter_csv` ran five tests. The parser split the comma inside quotes in `A,"B,C"`. Empty and plain fields passed. Quoted commas, escaped quotes, and mixed inputs failed. The agent cited the split operation on line 4.

## Additional checks

- The six offline SDK, context, delivery, loop, investigation, and evaluation test modules passed 110 checks with simulated transport.
- The grader self-tests passed 100 CSV and 96 pagination checks. A search hit alone does not satisfy a direct-read requirement.
- The offline walkthrough shows six scripted decisions and three tool calls with zero provider requests. This exercises the loop without consuming quota.

## Problems encountered

An earlier pagination plan failed JSON parsing. A compact single-line plan instruction preserved the validator and produced a valid plan in the recorded run. A separate cold Docker readiness check stopped before any model request. The subsequent authorized run used a fresh task after prewarming. These are integration observations. We have not established an upstream SDK defect.

[Original test notes](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/BUILDING_BLOCKS_TESTED.md) · [Earlier validation results](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/evidence/verified-runs.json) · [V4 video and evidence](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/tag/demo-v4)
