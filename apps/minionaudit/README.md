# MinionAudit — OpenMinion 0.1 Execution Trace Guardrail & Cortensor PoI Consensus Verifier

**Built for Cortensor Hackathon #5 on DoraHacks (`$1,150 USD`)**

`MinionAudit` is a security, safety-guardrail, and verification companion built with the **`openminion==0.1.25` Python SDK** for agents routing inference through **Cortensor's Decentralized Router**. It validates multi-miner **Proof-of-Inference (PoI)** consensus using BFT median peer agreement, enforces tool-call safety guardrails (`PATH_TRAVERSAL_BLOCKED`, `DANGEROUS_SHELL_BLOCKED`, `TOOL_LOOP_BREAKER`, `BUDGET_CAP_EXCEEDED`), and exposes an **MCP JSON-RPC 2.0** endpoint + **A2A `/.well-known/agent.json`** card + **GitHub Pages War Room**.

- **Live GitHub Pages Demo:** `https://briantrivo.github.io/minionaudit-cortensor/`
- **Video Demo (1080p):** `demo/minionaudit_demo_1080p.mp4`
- **Verified `openminion==0.1.25` Evidence:** [`runs/openminion_sdk_verify.json`](runs/openminion_sdk_verify.json)

## Architecture & Core Modules
1. **Native OpenMinion `0.1.25` SDK Bridge (`src/openminion_sdk_bridge.py`)**
   - Uses `openminion.tool` (`@tool`) and `openminion.Agent` primitives to register read-only audit tools (`audit_openminion_trace`, `verify_cortensor_poi`) and quarantine-gated write tool (`write_poi_receipt`), with clean Python 3.10 stdlib fallback.
2. **Cortensor Router BFT PoI Verifier (`src/cortensor_router.py`)**
   - Supports OpenAI-compatible Cortensor Router endpoints (`CORTENSOR_ROUTER_URL`, `CORTENSOR_API_KEY`) plus deterministic multi-miner PoI simulation computing pairwise token cosine similarity and slashing Byzantine outliers via median agreement.
3. **OpenMinion Trace & Guardrail Auditor (`src/openminion_trace.py`)**
   - Parses `session_id`, `run_id`, `tool_calls`, `tokens_used`, `cost_usd`, and `artifacts`, enforcing sandbox path checks, shell allowlists, repeated-loop breakers, and cost limits.
4. **Dual-Mode War Room UI & MCP Server (`web/index.html`, `docs/index.html`, `src/server.py`)**
   - Full REST (`/api/health`, `/api/sdk-status`, `/api/audit-trace`, `/api/verify-poi`) + `/mcp` + `/.well-known/agent.json` locally on port `8840`, plus standalone browser mode on GitHub Pages.

## Quick Start & Reproducibility

**With real `openminion==0.1.25` SDK (Python `>=3.11`):**
```bash
uv run --python 3.11 --with openminion==0.1.25 python scripts/verify_openminion_sdk.py
uv run --python 3.11 --with openminion==0.1.25 python -m unittest discover -s tests -v
```

**Zero-dependency local mode (Python `3.10+`):**
```bash
python -m unittest discover -s tests -v
python scripts/probe_live.py
python -m src.cli audit-trace --preset injection_loop
python -m src.cli verify-poi --miners 6 --byzantine-pct 33
python -m src.cli serve --port 8840
```

## Actionable OpenMinion `0.1.25` Feedback & Build Notes
- [OPENMINION_FEEDBACK.md](OPENMINION_FEEDBACK.md) — concrete SDK ergonomics, schema, and PoI guardrail findings.
- [BUILD_NOTES.md](BUILD_NOTES.md) — building blocks tested matrix (`@tool`, `Agent`, action policy scopes, Python `3.11` vs `3.10`).

## License
MIT License — see [LICENSE](LICENSE).
