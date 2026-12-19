# Release notes

## demo-v4 · 19 December 2026 UTC

[Video](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/Issue-Agent-v4.mp4) · [English captions](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/Issue-Agent-v4.en.srt) · [Run summary](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/run-summary.json)

The public demo uses [commit `b1b51930`](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/commit/b1b519301cae5f726411a3b5a25559cdd5d85051). Its [source manifest](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/evidence/source.sha256) covers the 297 source files of revision `3f22436e`. The GitHub release adds the English recording, captions, and redacted evidence as assets. It leaves the application code unchanged.

| Evidence | Pagination requests | CSV requests | Result |
| --- | ---: | ---: | --- |
| [Earlier validation](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/evidence/verified-runs.json) | 8 | 5 | Both localized |
| [Video recording](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/run-summary.json) | 8 | 6 | Both localized |

The two rounds used the same source revision and sample snapshots. The recorded CSV investigation read the parser a second time. Use the video run summary when comparing timings and counts with the recording.
