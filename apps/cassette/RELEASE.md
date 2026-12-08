# Release Notes – cassette

## v0.1.0 – 2026-12-08

- Initial release for Cortensor Hackathon #5.
- `record` starts a local proxy that speaks the Ollama `/api/chat` protocol, forwards each call to the real model and appends the request/response pair to `cassette.jsonl`.
- `replay` serves the recording in call order and compares each live request with it; `--strict` turns any difference into exit code 2 with the first diverging message printed.
- `compare`, `diff`, `inspect` for output hashes, request-level differences and per-call tool usage.
- Request keys mask run ids, capture ids, hashes and clocks, so a cassette survives a runtime upgrade (a naive hash match missed 12/12 requests on a three-call run).
- Example agent `agent/opsbrief.py`: on-call triage with two read-only tools, a runbook reader, one dangerous tool behind an approval callback and a typed `Briefing` output.
- 7 offline tests, no model and no network.
- Demo video (3:03): https://youtu.be/BksLnSni3hI
