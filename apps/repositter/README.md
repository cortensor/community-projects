# RepoSitter

A GitHub issue and pull request triage agent that remembers, built on the OpenMinion Python SDK for Cortensor Hackathon #5.

1. Repository: https://github.com/Godson-droid/repositter
2. Dashboard: https://godson-droid.github.io/repositter/
3. Demo video: https://youtu.be/s-pxa3iJuQ8
4. DoraHacks BUIDL: https://dorahacks.io/build/51339
5. Community projects PR: https://github.com/cortensor/community-projects/pull/224

## What it does

RepoSitter fetches open issues and pull requests, skips items already triaged in earlier runs through persistent memory, classifies each new item through a bounded subagent returning a typed report, records each verdict in memory with a store read back, and proposes one label write through a dangerous tool that the policy engine holds until a human approves on the same thread. Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Multi router quorum voting uses Portal Gemma, Gemini and Groq independently and concurrently, preserves dissent, shows ties instead of forcing a winner, and applies a deadline. Maintainer chat has multi turn memory and never writes. The dashboard is interactive.

## Setup

Python 3.11 or newer. Create a venv, install `requirements.txt` (`openminion==0.1.27`), generate the OpenMinion config from `config/agents.example.json`, give the loopback relay your provider key, admit the rubric skill, then run `run.py` against a repo you own first. Judge setup with your own key uses `scripts/judge_setup.py`. Full steps are in the repository README. No key is stored in the repo, proof, or bundle.

## SDK workflow

Scan, classify, record and propose are all stages proven on OpenMinion SDK 0.1.27. Live scan fetched 25 open items, classify returned a typed TriageReport for PR #1202, record landed after a caught silent refusal retry with store read back, propose held with zero writes, and approved resume executed exactly one mock write with zero real GitHub writes.

## Working example

Try the interactive dashboard at https://godson-droid.github.io/repositter/ . Portal live quorum votes were crash bug 0.98, docs docs 0.98 and webhook retries feature 0.98, all unanimous. Polling was majority question 0.90 with Gemini and Groq feature dissent preserved. Maintainer chat answers from the triage record, can compare verdicts and surface correction notes, has multi turn memory, and never writes to GitHub. Writes still wait for the approval gate.

## Video

Final cut, public, AI disclosed, 3:35: https://youtu.be/s-pxa3iJuQ8

## Current proof state Dec 18 2026

Current facts: OpenMinion SDK 0.1.27 with all stages proven. 106 tests passing and 22 findings. Offline evidence verifier 23/23. CI run 119 green. Portal Gemma is the primary classify route and its recorded quorum vote is preserved. Multi router quorum preserves dissent and applies a deadline. Maintainer chat has multi turn memory and never writes. The dashboard is interactive. Repo, dashboard and Dora links are current. Issue 1230 narrowing is on hold for the maintainer. Issue 805 remains open and PR 815 is merged.

Benchmark: frozen 90 labelled issues. V2 scored 70.0 percent (63/90) against a 52.2 percent baseline and the v3 preregistered negative at 68.9 percent is kept. An untouched holdout of 33 items scored 48.5 percent (16/33), reported as the generalization gap. V4 scored 81.1 percent overall (73/90) with feature recall 95 percent (19/20). V5 is a mixed negative with docs recall 61.5 percent (8/13) and question recall 9.5 percent (2/21). The earlier overall accuracy claim for v5 is not used because it is unverified. V6 was a blocked negative and later completed 33 of 56 items with 23 errors and question recall 8.3 percent. V7 used a fresh holdout of 54 items with question recall 43.3 percent (13/30), secondary question recall 73.3 percent (22/30), guard exploratory accuracy 50 percent (27/54), and docs recall 66.7 percent (8/12). V8 fresh guard confirmation neutral across 103 rows in 16 fresh repositories, guard never fired and remains unconfirmed.

Portal detail: low token budgets returned empty reasoning. `max_tokens` 512 returned usable bug JSON and 1024 returned usable docs JSON, while 128 stayed empty (F21). The pipeline classifies via Portal Gemma when `CORTENSOR_API_KEY` is set, with `max_tokens` floored at 512, retry at 1024, and subagent fallback (F22).

## Building blocks tested

Agent execution with typed outputs, custom tools, built in skill tools, persistent memory, bounded subagent delegation, sessions, permissions and policy, diagnostics, and the Cortensor Portal gateway were tested. Full detail is in `BUILDING_BLOCKS_TESTED.md` in this entry.

## What we learned

Cross run state belongs in memory, not session context. A held write and an approved resume can be proven without touching a real repository. Token budget decides whether Portal Gemma returns usable JSON. Benchmark negatives and the v7 need for fresh confirmation are reported plainly. Full detail is in `WHAT_WE_LEARNED.md` in this entry, and limits are stated in `STATUS.md`.

Findings matrix: 1 maintainer confirmed with merged fix, 2 filed upstream without maintainer confirmation, 17 self reported, 2 historical. F2 issue 1275 filed after duplicate search, related 329 closed and 1159 distinct. Dashboard Classify live uses a locally run endpoint with judge own key, hosted page exposes no key.
