# Release

RepoSitter, Cortensor Hackathon #5 entry, updated 2026-12-17.

- Repository: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video: https://youtu.be/WZZWMHsCNjQ
- SDK: `openminion==0.1.27`
- Tests: 102 passing
- Findings: 22 numbered findings, F1 to F22

This release state includes scan, classify, record, and propose proof
on SDK 0.1.27, including approved resume with exactly one mock write
and zero real GitHub writes, offline evidence verifier with 21
checks, plus Portal/Gemma evidence (F21): usable JSON at max_tokens
512 and 1024, empty at 128, pipeline classifies via Portal Gemma when key set, subagent fallback.

Update 2026-12-17: 90 tests, benchmark upgraded: 90 labelled issues, 68.9 percent against 52.2 percent keyword baseline; frozen 36 subset 66.7 percent, docs recall 66.7 percent, upstream issue 1230 filed.

Quorum and chat update 2026-12-17: multi router voting Portal Gemma, Gemini and Groq with dissent and latency preserved, recorded four items three unanimous one Gemini 503 absorbed, maintainer chat grounded answers, POST /quorum and POST /chat, 90 tests. See docs/QUORUM_CHAT.md in the main repo.

V4 taxonomy update 2026-12-17: 93 tests passing, offline evidence verifier 20/20 checks. Frozen 90-issue benchmark v4 taxonomy 81.1 percent (73/90), feature recall 95 percent (19/20); v2 70.0 percent and the v3 preregistered negative 68.9 percent are kept. Untouched 33-item holdout 48.5 percent (16/33) is reported as the generalization gap. See docs/BENCHMARK.md and docs/PREREGISTRATION.md in the main repo.

V5 docs/question update 2026-12-17: 96 tests passing, offline evidence verifier 21/23 checks. Frozen 90-issue benchmark rerun with the pre-registered v5 taxonomy (docs/question cues, checkpointed, 90/90, 0 errors, all Portal Gemma): 80.0% accuracy (72/90), one issue below v4 81.1% (73/90), so v4 stays the headline and v5 is reported as a mixed negative. Docs recall 61.5% (8/13) and question recall 9.5% (2/21), both below the 50% targets; docs precision 72.7%, question precision 100%. Mean classify latency 5.957 seconds (median 5.677, p95 8.524). Full evidence in docs/BENCHMARK.md and runs/benchmark/proof-v5.json in https://github.com/Godson-droid/repositter (commit f515655).

V7 question update 2026-12-17: 102 tests passing, offline evidence verifier 23/23 checks. Repo label semantics preregistered in docs/PREREGISTRATION.md section 9; fresh holdout 54 items, 0 errors: question recall 43.3% (13/30), secondary question recall 73.3% (22/30), docs guard exploratory accuracy 50.0% (27/54). Headline stays v4 taxonomy 81.1% (73/90); v5 mixed negative kept. Full evidence in docs/BENCHMARK.md in https://github.com/Godson-droid/repositter (commit 3ae710a).
