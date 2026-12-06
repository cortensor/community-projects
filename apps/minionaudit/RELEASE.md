# Release Notes - MinionAudit

## v0.1.0 - 2026-12-06

- Initial release for Cortensor Hackathon #5.
- Native `openminion==0.1.25` `@tool` registry (`audit_openminion_trace`, `verify_cortensor_poi`, `write_poi_receipt`) with approval & quarantine gating (`src/openminion_sdk_bridge.py`).
- Byzantine-Fault-Tolerant median peer-agreement PoI consensus verifier (`src/cortensor_router.py`), loop/traversal/shell/budget guardrail (`src/openminion_trace.py`), MCP JSON-RPC 2.0 + A2A server (`src/server.py`), and dual-mode GitHub Pages studio (`docs/index.html`).
- Verified against real `openminion==0.1.25` (`runs/openminion_sdk_verify.json`) and zero-dependency Python 3.10 fallback.
