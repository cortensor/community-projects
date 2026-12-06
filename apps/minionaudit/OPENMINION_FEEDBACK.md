# Developer Feedback on OpenMinion 0.1 (`openminion==0.1.25`) & Cortensor Integration

Tested hands-on against **`openminion==0.1.25`** from PyPI (Python `3.11.15` on Windows 11 x86_64 via `uv`) plus zero-dependency fallback on Python `3.10.x`:

1. **Lazy `__getattr__` Exports in `openminion/__init__.py`:** `dir(openminion)` does not list `Agent` or `tool` until accessed explicitly (`from openminion import Agent, tool`). Exporting `__all__` or `.pyi` typing stubs improves IDE autocomplete and static inspection for hackathon builders.
2. **Environment-Marker & Python `3.10` Compatibility Friction:** Because `openminion==0.1.25` sets `requires-python >= 3.11`, polyglot/enterprise sandboxes running Python `3.10` fail `uv`/`pip` resolution when declaring `"openminion>=0.1.25"` without a `; python_version >= '3.11'` marker. Documenting the marker pattern (and keeping trace verification scripts 3.10-safe) removes onboarding friction.
3. **Quarantine Gate Coupling Between Read-Only Audit Tools and `write_safe` Tools:** OpenMinion's `@tool(..., min_scope="read_only" | "write_safe")` and `tool_family_spec()` are clean primitives. Pairing them with an explicit pre-write `QUARANTINED` invariant ensures a failing safety/PoI audit cannot reach disk mutation even under human misclick.
4. **Standardized JSON Run-Trace Export Schema:** Shipping an explicit `openminion run export --format trace-v1.json` with deterministic `tool_calls[]`, `tokens_used`, `cost_usd`, and `artifacts[]` allows CI gates, MCP servers, and third-party PoI auditors (`MinionAudit`) to verify agent behavior without parsing internal SQLite tables.
5. **Byzantine-Fault-Tolerant Median PoI Consensus Hook:** Using BFT median peer similarity (`sorted_sims[n // 2]`) instead of arithmetic mean prevents a `33%` Byzantine miner minority from dragging honest Cortensor nodes below the safety quorum threshold (`0.65`).

See [BUILD_NOTES.md](BUILD_NOTES.md) and raw verified output in [runs/openminion_sdk_verify.json](runs/openminion_sdk_verify.json).
