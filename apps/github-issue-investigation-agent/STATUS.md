# Project status

**Controlled demo available** · [demo-v4](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/tag/demo-v4) · [Source snapshot](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/tree/b1b519301cae5f726411a3b5a25559cdd5d85051)

The agent localized both controlled Python issues in the recorded runs. Each run used a fixed snapshot, limited tool permissions, registered tests, and a separate evidence check. Source citations and reproduction steps let a maintainer verify the diagnosis.

## Limits

- The examples cover two synthetic issues. Arbitrary repository investigation, patches, and automatic commits are disabled.
- The full driver pins the Windows interpreter layout and dependency contents. Docker startup time can vary. The [offline instructions](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/docs/REPRODUCE.md) describe the tested environment.
- Replaying a controlled live investigation requires separate credentials, quota, environment setup, and authorization. The public package provides offline examples and redacted live evidence.
- The recorded model provider was DeepSeek. Cortensor Portal has a separate example that we checked offline.

## Next checks

Compare cold and warm startup timing, repeat both cases across model runs, and compare Portal using the same evidence criteria when access is available.
