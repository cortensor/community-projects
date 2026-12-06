# Build Notes: MinionAudit on OpenMinion 0.1.25

Environment tested:
- **SDK verification environment:** `openminion==0.1.25` from PyPI via `uv`, Python 3.11.15, Windows 11 x86_64.
- **Zero-dep fallback environment:** Python 3.10.x stdlib-only (`web`, `cli`, `server`, PoI math, trace audit, MCP/A2A).
- **Cortensor Router / Portal:** OpenAI-compatible router adapter (`call_live_cortensor_router` via `CORTENSOR_ROUTER_URL` + `CORTENSOR_API_KEY`), paired with deterministic multi-miner PoI simulator for reproducible verification without paid/external API keys.

## Building Blocks Tested

| Building Block | How MinionAudit Uses It | Observations on `openminion==0.1.25` |
| --- | --- | --- |
| `@tool` decorator (`openminion.tool`) | Registers `audit_openminion_trace` (`read_only`), `verify_cortensor_poi` (`read_only`), and `write_poi_receipt` (`write_safe`) | Clean DX: attaches `tool_decl` and `tool_family_spec()` cleanly. Lazy package exports in `openminion.__init__` keep import time fast, though IDE autocomplete/static inspection only discovers `tool` and `Agent` via `__getattr__`. |
| `Agent` signature (`openminion.Agent`) | Inspectable agent wiring (`name`, `instructions`, `tools=[...]`, `output_type`) | Well-structured keyword-only constructor makes it obvious how read-only vs write-safe tools separate at agent boundaries. |
| Action policy scopes (`min_scope`, `dangerous`, `idempotent`) | Marks safety auditors `read_only` + `idempotent=True` and receipt export `write_safe` | Good safety primitive; adding an explicit quarantine hook so a failing audit verdict blocks downstream `write_safe` calls reinforces bounded autonomy. |
| Python version support (`>=3.11`) | Verified on Python 3.11.15; added bridge fallback on 3.10 | `openminion==0.1.25` requires Python `>=3.11`. Providing an explicit version check + dual-mode bridge lets Python 3.10 environments inspect traces offline while 3.11+ binds native `@tool` specs. |

## What We Learned & Actionable Feedback

1. **Lazy `__getattr__` exports in `openminion/__init__.py`:** `dir(openminion)` does not list `Agent` or `tool` until accessed or declared in `__all__`. Exporting `__all__` or static typing stubs improves IDE autocomplete for first-time Hackathon builders.
2. **Pre-execution `QUARANTINED` hook between Read Audit and Write Tools:** Pairing `@tool(..., min_scope="write_safe")` with deterministic trace/PoI gates (`QUARANTINED` blocks disk mutation even if a human accidentally clicks approve) closes prompt-injection escalation paths.
3. **Standardized JSON Run-Trace Export Schema:** A canonical `openminion run export --format trace-v1.json` with deterministic `tool_calls[]`, `tokens_used`, `cost_usd`, and `artifacts[]` lets CI gates and third-party auditors consume traces without scraping internal state.
4. **Live PoI Median Peer Agreement:** Replacing arithmetic mean peer similarity with BFT median similarity prevents 33% Byzantine miner outliers from dragging honest Cortensor miners below quorum threshold.

Raw verification output captured from `openminion==0.1.25` is stored in `runs/openminion_sdk_verify.json`.
