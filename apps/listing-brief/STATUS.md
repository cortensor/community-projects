# Status

Project: Listing Brief. Version 0.1.0. Status: working example, first release.

## Works today

- Deterministic composer (`compose`) and tools (`list_listings`, `read_listing`, `extract_fields`, `flag_entry_blockers`, `submit_brief`).
- OpenMinion agent run with a real local model (qwen2.5:7b via Ollama), cross-checked against the composer. Two recorded runs in `docs/examples/`.
- 21 tests (`PYTHONPATH=. pytest -q`), none of which call a real model.

## Known issues

- qwen2.5:3b did not complete the task in our tries; use a 7B-class model.
- A run takes minutes on a CPU-only machine.
- Extraction rules fit our intake-note format only.
- Cortensor Portal and Gemma4 are untested (no access).

## Roadmap

- Try Portal when access is available.
- More note formats, and a run over a larger set of notes to see how often it succeeds.
