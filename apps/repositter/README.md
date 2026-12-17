# RepoSitter

A GitHub issue and pull request triage agent that remembers, built on
the OpenMinion Python SDK for Cortensor Hackathon #5.

- Repository: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video: https://youtu.be/A8kSJLWZbfE
- DoraHacks BUIDL: https://dorahacks.io/build/51339
- Community projects PR: https://github.com/cortensor/community-projects/pull/224

## What it does

RepoSitter fetches open issues and pull requests, skips items already
triaged in earlier runs through persistent memory, classifies each new
item through a bounded subagent returning a typed report, records each
verdict in memory with a store read back, and proposes one label write
through a dangerous tool that the policy engine holds until a human
approves on the same thread.

## Setup

Python 3.11 or newer. Create a venv, install `requirements.txt`
(`openminion==0.1.27`), generate the OpenMinion config from
`config/agents.example.json`, give the loopback relay your provider
key, admit the rubric skill, then run `run.py` against a repo you own
first. Full steps are in the repository README.

## Current proof state (2026-12-16)

SDK `openminion==0.1.27`, 68 tests passing, 22 numbered findings
(F1 to F22). Live scan fetched 25 open items, classify returned a
typed TriageReport for PR #1202, record landed after a caught silent
refusal retry, propose held with zero writes, and approved resume
executed exactly one mock write with zero real GitHub writes.
Offline evidence verifier passes 11 checks (JUDGE.md). Portal/Gemma:
low token budgets returned empty reasoning, then max_tokens 512
returned usable bug JSON and 1024 usable docs JSON, while 128 stayed
empty (F21). Usable Gemma classification is proven in the Portal
playground; the pipeline classifies via Portal Gemma when CORTENSOR_API_KEY is set (max_tokens floored at 512) with subagent fallback.

Upstream issue already filed: https://github.com/openminion/openminion/issues/1230 (Groq tool names leaking into submit_output-only internal calls).

## Benchmark (Dec 17)

36 labelled closed issues from four public repositories: RepoSitter 63.9% accuracy (23/36) vs 50.0% keyword baseline, 100% bug recall, 1.648s mean latency, $0.2913 per 1,000 issues. Multi-repo scan: 25 + 25 items, plus a live classify endpoint. 68 tests. Details: https://github.com/Godson-droid/repositter/blob/main/docs/BENCHMARK.md Proof: runs/benchmark/proof.json in the main repo. Demo: https://youtu.be/A8kSJLWZbfE
