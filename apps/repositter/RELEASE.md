# Release

RepoSitter, Cortensor Hackathon #5 entry, updated 2026-12-16.

- Repository: https://github.com/Godson-droid/repositter
- Dashboard: https://godson-droid.github.io/repositter/
- Demo video: https://youtu.be/A8kSJLWZbfE
- SDK: `openminion==0.1.27`
- Tests: 68 passing
- Findings: 22 numbered findings, F1 to F22

This release state includes scan, classify, record, and propose proof
on SDK 0.1.27, including approved resume with exactly one mock write
and zero real GitHub writes, offline evidence verifier with 11
checks, plus Portal/Gemma evidence (F21): usable JSON at max_tokens
512 and 1024, empty at 128, pipeline classifies via Portal Gemma when key set, subagent fallback.

Update 2026-12-17: 68 tests, benchmark 63.9 percent against 50.0 percent baseline, upstream issue 1230 filed.
