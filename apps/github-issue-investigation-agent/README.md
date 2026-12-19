# GitHub Issue Investigation Agent

**Cortensor Hackathon #5** · Python 3.12 · OpenMinion 0.1.9 · Docker

[Download the 4 min 43 s English demo](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/download/demo-v4/Issue-Agent-v4.mp4) · [Captions and run evidence](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/releases/tag/demo-v4) · [Public source](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo) · [Setup guide](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/README.md)

A catalog request fails with HTTP 422. A CSV parser turns two fields into three. Which lines should a maintainer inspect first? The agent reads a fixed Python snapshot, runs registered tests, and returns an explanation with direct source citations. The maintainer decides what to change.

## Watch the investigations

| Video | Input | What the agent found |
| --- | --- | --- |
| 00:52 | [Page two should return products 4, 5, and 6](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/src/cases/pagination/issue.md) | The [client](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/src/cases/pagination/repo/catalog_client.py#L7) sends `page_size`. The [service](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/src/cases/pagination/repo/catalog_service.py#L10-L12) requires `limit` and rejects the request. Both test groups reproduced the failure. |
| 02:53 | [A comma inside a quoted CSV field](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/src/phase2_benchmark/public/t2/issue.md) | The [parser](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/src/phase2_benchmark/public/t2/repo/csv_parser.py#L4) splits every comma. The plain and empty-field tests passed. Three quote-related tests failed. |

Both controlled examples used a live DeepSeek model. Each successful localization required a reproduced failure observed before evaluation and direct citations in a single supported explanation. The agent did not write a patch. Two cases cannot establish a reliability rate.

## Run an offline example

Download [the pinned source archive](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/archive/b1b519301cae5f726411a3b5a25559cdd5d85051.zip) and extract it without modifying `src`. Open PowerShell 7 in the directory containing `src`. Use the standard Windows x64 installation of CPython 3.12.10. These commands require no API key or Docker daemon.

```powershell
python -I -B -S src/demos/controlled_cases/grading/pagination/selftest.py
python -I -B -S src/demos/controlled_cases/grading/csv/selftest.py
New-Item -ItemType Directory -Path work, proof -Force | Out-Null
$packages = Join-Path (Get-Location).Path 'packages'
python -I -B -S src/demos/controlled_cases/driver/run.py pagination $packages unit
```

Expect 96 pagination checks and 100 CSV checks. The last command prints an `offline-...` ID and `offline_complete`. In the matching JSON receipt under `proof`, check that `dispatch` is 0 and `cleanup` is true. The offline loop uses scripted replies and a simulated test service. The `packages` argument is a path placeholder in this mode. Replace `pagination` with `csv` to run the second case.

The [full walkthrough](https://github.com/jingruizheng28-hub/github-issue-investigation-agent-demo/blob/b1b519301cae5f726411a3b5a25559cdd5d85051/docs/REPRODUCE.md) covers the pinned dependencies, SDK checks, and container prerequisites. The recorded live investigations used controlled authorization, isolated test execution, and up to eight potentially billable requests per case. Credentials and consumed authorizations stay outside the distribution.

## Review the implementation

- [SDK workflow](SDK_WORKFLOW.md) traces each tool proposal from OpenMinion to the host and back.
- [Building Blocks Tested](BUILDING_BLOCKS_TESTED.md) separates observed model calls, test failures, and offline checks.
- [What We Learned](WHAT_WE_LEARNED.md) describes concrete improvements for SDK and Cortensor developers.
- [Project status](STATUS.md) and [release notes](RELEASE.md) document the scope and distinguish the two validation rounds.

## Team

- **jingrui zheng (B)** built the repository environment, Docker isolation, registered test execution, and independent grading.
- **chuanyu lin (A)** built the runtime, OpenMinion integration, investigation loop, tool policies, and evidence-based reporting.

The community repository's [MIT license](../../LICENSE.md) covers the documentation contributed here. This entry links to the external project without changing its licensing terms.
