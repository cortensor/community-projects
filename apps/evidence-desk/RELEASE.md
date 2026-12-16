# Release notes

## v0.1.0 — Cortensor Hackathon #5

- Deterministic grounding: exact quotes with character offsets, figure consistency, freshness window
- SQLite duplicate memory checked before any model spend
- Two-turn OpenMinion workflow, same session: READ_ONLY gatherer tools (`tool_calls: 2` in captured real-model runs), then structured Pydantic verdict
- Bounded subagent reviewer; WRITE_SAFE packet tool gated by human approval (denial writes nothing)
- Labelled deterministic fallback — a model verdict is never faked
- URL sources supported; live Cortensor Hackathon #5 docs scenario captured in `examples/`
- 21 zero-key tests; SDK pin `openminion==0.1.26` verified 14 Dec 2026
