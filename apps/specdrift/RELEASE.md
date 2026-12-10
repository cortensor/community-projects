# Changelog — SpecDrift

## v0.1.0 (2026-12-08)
- Initial release for **Cortensor Hackathon #5** on `openminion==0.1.25`.
- Implemented deterministic Python AST vs Markdown drift analyzer (`scan_python_ast`, `scan_markdown_docs`, `compute_drift`, `apply_confined_patch`).
- Built OpenMinion `0.1.25` multi-agent workflow (`SpecDriftCoordinator`, bounded `drift_verifier` subagent, durable session-resuming `specdrift_patcher`, `ActionPolicy` approval gating, and `run_stream()` telemetry).
- Added portable `MemoryBundle` baseline export/import & line-accurate regression diffing (`IMPROVED` / `REGRESSED` / `STABLE`).
- Benchmarked real live OpenAI-compatible runs across `ag/gemini-4-hydrogen-low`, `gemini/gemini-3.5-flash-lite`, `oc/hy4-flash-free`, and `gemini/gemma-4-31b-it` (with honest `PASS`/`FALLBACK`/`TIMEOUT`/`429` telemetry).
- Filed upstream bug report `openminion/openminion#1038` and substantive fix PR `openminion/openminion#1039` (`16/16` unit tests passing).
