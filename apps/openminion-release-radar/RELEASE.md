# Release Notes – OpenMinion Release Radar

## v0.1.0 – 2026-12-14
- Initial release built for **Cortensor Hackathon #5** using **`openminion 0.1.26`**.
- Added three idempotent `@tool` scanners (`scan_repository_layout`, `scan_code_risks`, `inspect_manifests`).
- Integrated `APIRuntime.from_config_path`, `Agent`, read-only `approval_callback`, SQLite session persistence, and `capability_runtime_diagnostics`.
- Validated live end-to-end execution with local Ollama (`qwen2.5:3b`) on `D:\谢洋\workspace\sollens`.
- Documented OpenMinion 0.1.26 building blocks tested and actionable findings in `docs/`.
