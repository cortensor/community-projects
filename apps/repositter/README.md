# RepoSitter

A GitHub issue and pull request triage agent that remembers, built on
the OpenMinion Python SDK for Cortensor Hackathon #5.

- Repository: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video: https://youtu.be/WZZWMHsCNjQ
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

## Current proof state (2026-12-17)

SDK `openminion==0.1.27`, 102 tests passing, 22 numbered findings
(F1 to F22). Live scan fetched 25 open items, classify returned a
typed TriageReport for PR #1202, record landed after a caught silent
refusal retry, propose held with zero writes, and approved resume
executed exactly one mock write with zero real GitHub writes.
Benchmark upgraded 2026-12-17: 90 labelled closed issues frozen before the run, v2 calibrated ensemble 70.0 percent (63/90) against 52.2 percent keyword baseline; v3 preregistered negative result 68.9 percent, feature recall 45 percent, weak spot secondary category; frozen 36 subset 66.7 percent, docs recall 41.7 to 66.7 percent. Offline evidence verifier passes 23 checks (JUDGE.md). Portal/Gemma:
low token budgets returned empty reasoning, then max_tokens 512
returned usable bug JSON and 1024 usable docs JSON, while 128 stayed
empty (F21). Usable Gemma classification is proven in the Portal
playground; the pipeline classifies via Portal Gemma when CORTENSOR_API_KEY is set (max_tokens floored at 512) with subagent fallback.

Quorum and chat update 2026-12-17: multi router voting Portal Gemma, Gemini and Groq with dissent and latency preserved, recorded four items three unanimous one Gemini 503 absorbed, maintainer chat grounded answers, POST /quorum and POST /chat, 90 tests. See docs/QUORUM_CHAT.md in the main repo.

V4 taxonomy update 2026-12-17: 93 tests passing, offline evidence verifier 20/20 checks. Frozen 90-issue benchmark v4 taxonomy 81.1 percent (73/90), feature recall 95 percent (19/20); v2 70.0 percent and the v3 preregistered negative 68.9 percent are kept. Untouched 33-item holdout 48.5 percent (16/33) is reported as the generalization gap. See docs/BENCHMARK.md and docs/PREREGISTRATION.md in the main repo.

V5 docs/question update 2026-12-17: 96 tests passing, offline evidence verifier 21/23 checks. Frozen 90-issue benchmark rerun with the pre-registered v5 taxonomy (docs/question cues, checkpointed, 90/90, 0 errors, all Portal Gemma): 80.0% accuracy (72/90), one issue below v4 81.1% (73/90), so v4 stays the headline and v5 is reported as a mixed negative. Docs recall 61.5% (8/13) and question recall 9.5% (2/21), both below the 50% targets; docs precision 72.7%, question precision 100%. Mean classify latency 5.957 seconds (median 5.677, p95 8.524). Full evidence in docs/BENCHMARK.md and runs/benchmark/proof-v5.json in https://github.com/Godson-droid/repositter (commit f515655).

V7 question update 2026-12-17: 102 tests passing, offline evidence verifier 23/23 checks. Repo label semantics preregistered in docs/PREREGISTRATION.md section 9; fresh holdout 54 items, 0 errors: question recall 43.3% (13/30), secondary question recall 73.3% (22/30), docs guard exploratory accuracy 50.0% (27/54). Headline stays v4 taxonomy 81.1% (73/90); v5 mixed negative kept. Full evidence in docs/BENCHMARK.md in https://github.com/Godson-droid/repositter (commit 3ae710a).
