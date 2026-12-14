# Project Status – OpenMinion Release Radar

**Maintainer:** @xieyangbaba-lab  
**Current Version:** v0.1.0  
**Status:** Active (Cortensor Hackathon #5)

---

## Current State

- Built on **`openminion==0.1.26`** Python SDK (`APIRuntime`, `Agent`, `@tool`, SQLite sessions, `capability_runtime_diagnostics`).
- Verified end-to-end against a real local **Ollama (`qwen2.5:3b`)** model on Windows 11 (RTX 4070), executing all 3 repository scanning `@tool` functions through OpenMinion's action-policy `approval_callback`.
- Unit tests (`unittest`) passing `3/3`; real model-backed scan output captured in `sample-output/sollens-triage-report.json`.

## Next Steps

- Test against Cortensor Portal / Router `cortensor` provider (`http://127.0.0.1:8080/api/v2/completions`) once Portal credentials are available.
- Add SARIF export format for CI pull-request annotations.

## Known Issues (OpenMinion 0.1.26 Observations)

- Enabling `Agent(output_type=...)` or `forced_tools=[...]` with small local Ollama models (`qwen2.5:3b`) triggers `invalid_task_context_update` in `task_entry.py`, and console-channel responses carry an `"openminion: "` prefix before JSON coercion (documented in `docs/BUILDING_BLOCKS_TESTED.md`).
- `openminion verify` fails in `pip`-installed environments because `unit` expects a source-tree `tests/` directory next to `site-packages`.
