# Release notes

## Unreleased

Nothing yet.

## Publishing to PyPI

The `release` workflow publishes when a `v*` tag is pushed, using PyPI trusted publishing, so no token is stored in
the repository. Before the first release, the PyPI account owner adds a pending trusted publisher at
pypi.org (Account settings, Publishing): project `firstbad`, owner `Investorquab`, repository `Firstbad` (the case GitHub reports; `firstbad` was rejected), workflow
`release.yml`, environment `pypi`. Then:

1. Set `version` in `pyproject.toml` and `__version__` in `src/firstbad/__init__.py`, and move "Unreleased" above
   to that version.
2. Run `python scripts/check.py`, commit, and push `main`.
3. `git tag vX.Y.Z` and `git push origin vX.Y.Z`.

## v0.1.0 (16 Dec 2026)

First release, for Cortensor Hackathon #5. Published to PyPI as `firstbad`.

- `firstbad check PACKAGE --test FILE`: find where a bug starts and stops across PyPI releases. Each run is a bug,
  ok or couldn't-run verdict, and couldn't-run releases are never counted either way.
- `firstbad demo`: OpenMinion #251 on 28 OpenMinion releases, with no key, next to a plain yes/no bisect.
- `firstbad report SOURCE --package PKG --reported VERSION`: an OpenMinion agent writes the test from a bug report.
  FirstBad accepts it only from its own ledger. Then it searches the releases and quotes the release-note line
  behind the change, checked word for word.
- Safeguards found necessary on real-model runs: empty home folder and no inherited secrets for each test; tests
  without their symptom, tests that always fail and tests that hide every error are rejected; a result whose test
  never passes is reported as unconfirmed; a bug already seen is kept when the check limit is reached; an
  `inspect_package` tool so the agent explores without running tests; OpenMinion's token budget raised for the
  test-writing loop.
- `firstbad check --env NAME` passes `NAME` from your shell to the test, and `--env NAME=VALUE` sets it. No other
  variables from your shell reach the test. Named variables are part of the verdict cache key.
