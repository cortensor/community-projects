# Project Status — Cortensor Release Guard

- **Status:** Active (Cortensor Hackathon #5 Submission)
- **Version:** `0.1.0`
- **OpenMinion SDK:** `openminion==0.1.25` (Python `>= 3.11`, verified on Python `3.12.1` Windows 11)
- **Demo Video:** https://youtu.be/48VtmWJvMZo (3m 47s, EN voiceover + EN subtitles, live Ollama `qwen3:8b` run)
- **License:** MIT

## Verified Capabilities

- Two-layer neuro-symbolic release audit pipeline combining OpenMinion `0.1` (`APIRuntime`, `Agent`, `@tool`, `ActionPolicy`, sessions) with a deterministic Python AST/file gatekeeper.
- Zero-cost local inference via Ollama (`qwen3:8b`, native tool calling) + deterministic `echo` CI mode + secret-free `cortensor-portal` and `cortensor-router` provider configs.
- Automated test suite (`pytest`) and 7-scenario + live Ollama benchmark suite (`bench/run_benchmark.py`).
- Reproducible OpenMinion `0.1.25` alpha bug reports and actionable SDK recommendations (`OPENMINION_ALPHA_FINDINGS.md`, `WHAT_WE_LEARNED.md`).

## Known Limitations & Roadmap

- `v0.1.0`: Python AST symbol extraction (`ast.parse`) and AST executable-string CLI `--flag` verification (ignoring comments/docstrings).
- `v0.2.0` (planned): TypeScript/Rust symbol extraction via tree-sitter and Cortensor Portal live benchmark once hosted API capacity opens.
