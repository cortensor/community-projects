# Release notes

## v0.1.0 (17 Dec 2026)

First release, for Cortensor Hackathon #5.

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
