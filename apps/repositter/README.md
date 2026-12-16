# RepoSitter — GitHub triage agent that remembers

Cortensor Hackathon #5 submission built on the OpenMinion SDK 0.1.27.

RepoSitter scans open GitHub issues and pull requests, classifies each new item with a bounded delegated subagent, records decisions in persistent memory so repeat runs skip items already triaged, and holds every proposed GitHub write behind a human approval gate.

## Links

- Source repo: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video (public, captioned): https://youtu.be/Y56ADLbgwMk
- DoraHacks BUIDL 51339: https://dorahacks.io/build/51339
- Upstream issue: https://github.com/openminion/openminion/issues/805
- Upstream fix PR: https://github.com/openminion/openminion/pull/815

## Setup

Clone the source repo, install the pinned OpenMinion SDK 0.1.27, configure a GitHub token with read access for scanning (write actions stay approval-gated), then run the triage entry point documented in the source README. The test suite contains 41 tests.

## SDK workflow

Fetch open issues/PRs, skip items found in persistent memory, delegate classification of each new item to a bounded subagent, record the decision, and surface proposed labels/comments for human approval before any GitHub write.

## Building Blocks Tested

Persistent memory and memory search, delegated/bounded subagents, approval-gated writes, and repeat-run deduplication. 20 findings are documented in the source repo, including an honest record-stage gap.

## What We Learned

Memory-backed deduplication is what makes repeat triage runs cheap and trustworthy; bounded delegation keeps classification scoped; and an explicit approval gate is essential before an agent writes to a maintainer's repository.

## Limits

Classification quality depends on the configured model; the record stage has a documented gap; live Cortensor Portal/Gemma4 inference is not claimed where it was not exercised. See STATUS.md and the source repo findings for detail.

## License

MIT.
