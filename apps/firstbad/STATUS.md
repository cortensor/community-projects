# Status

**Active.** Version 0.1.0, built for Cortensor Hackathon #5.

## Works

- `firstbad demo`: the keyless OpenMinion #251 bisect, with a plain yes/no bisect for comparison.
- `firstbad check`: bisects any PyPI package's releases with your own test, using three verdicts. `--env` passes
  named variables to the test.
- `firstbad report`: from a GitHub issue, a file or text, an OpenMinion agent writes the test and FirstBad checks it
  against a ledger, searches the releases and finds the release-note line behind the change.
- Markdown and JSON reports, the release strip, a verdict cache, and per-release environments (uv or venv).
- CI: lint and tests on Linux and Windows, and the keyless demo on Linux.
- Published on PyPI as [`firstbad`](https://pypi.org/project/firstbad/) 0.1.0, by the `release` workflow through
  trusted publishing.

## Known limits

- With a real model, `report` was right on an easy issue (click#3458, 2 of 2 runs) and not fully right on a hard one
  (openminion#251, 0 of 9). See [docs/EVIDENCE.md](docs/EVIDENCE.md).
- Model-written tests run in an empty home folder without inherited secrets, but this is not a sandbox: a test can
  read files on disk. Read tests before approving them.
- PyPI packages only. No pre-built answer when a release can't be installed for your Python version.
- Without `GITHUB_TOKEN`, GitHub allows 60 API requests an hour, which blocked three of our runs.

## Next

- `firstbad sweep OWNER/REPO`: run `report` over a repository's open bug issues.
- Let the agent see the release where the bug is fixed while it writes the test, so it can make the test pass there.
