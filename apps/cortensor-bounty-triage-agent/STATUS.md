# Project Status

- **Version**: `0.1.0`
- **Status**: Submission candidate for Cortensor Hackathon #5
- **OpenMinion SDK Tested**: `openminion==0.1.27`
- **Test Suite**: `python -m pytest -v` (53/53 unit & workflow contract tests passing)
- **CI**: GitHub Actions workflow (`.github/workflows/ci.yml`) running pytest, three SDK diagnostics and offline replay
- **Live Model Verification**: Verified end-to-end on both contested (`Feel-ix-343/markdown-oxide #274` -> `SKIP`) and uncontested (`Feel-ix-343/markdown-oxide #541` -> `GO`) live GitHub issues with `Verdict Source: LLM (Parsed JSON)`.

The [updated demo](https://youtu.be/QD_oBjQeXTE) shows 53 passing tests, the live input workflow, three recorded decisions and offline review. The array comparison uses fixed responses. [OpenMinion #1218](https://github.com/openminion/openminion/issues/1218) tracks the SDK behavior separately.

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

The earlier comment-only rule returned GO on #1218 despite an existing assignee. The revised rule treats any assignment or visible competition signal as at least MEDIUM. A closed state still overrides the competition level. PR URLs in comments are leads for review. The workflow does not query GitHub's full cross-reference timeline.
