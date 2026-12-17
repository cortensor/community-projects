# Release

RepoSitter, Cortensor Hackathon #5 entry, updated 2026-12-16.

- Repository: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video: https://youtu.be/WZZWMHsCNjQ
- SDK: `openminion==0.1.27`
- Tests: 70 passing
- Findings: 22 numbered findings, F1 to F22

This release state includes scan, classify, record, and propose proof
on SDK 0.1.27, including approved resume with exactly one mock write
and zero real GitHub writes, offline evidence verifier with 11
checks, plus Portal/Gemma evidence (F21): usable JSON at max_tokens
512 and 1024, empty at 128, pipeline classifies via Portal Gemma when key set, subagent fallback.

Update 2026-12-17: 90 tests, benchmark upgraded: 90 labelled issues, 68.9 percent against 52.2 percent keyword baseline; frozen 36 subset 66.7 percent, docs recall 66.7 percent, upstream issue 1230 filed.

Quorum and chat update 2026-12-17: multi router voting Portal Gemma, Gemini and Groq with dissent and latency preserved, recorded four items three unanimous one Gemini 503 absorbed, maintainer chat grounded answers, POST /quorum and POST /chat, 90 tests. See docs/QUORUM_CHAT.md in the main repo.
