---
name: cortensor-endpoint-audit
description: Audit Cortensor routers, Remote MCP servers, and x402 API gateways using OpenMinion 0.1.26 read-only probes, guarded brief writing, and session-resumed remediation planning.
---

# Cortensor Endpoint Audit Skill

Use this workflow when verifying infrastructure endpoints before attaching them to an OpenMinion or Cortensor production agent:

1. **Read-Only Discovery (`min_scope="READ_ONLY"`)**
   - Call `probe_http_endpoint` on health/gateway URLs to verify TLS, status codes, HTTP 402 payment contracts, and latency SLAs.
   - Call `probe_mcp_server` on Streamable HTTP MCP endpoints to verify JSON-RPC 2.0 `initialize` and `tools/list` conformance.
   - Call `probe_cortensor_router` on Cortensor Router or OpenAI-compatible inference gateways.
2. **Guarded Artifact Generation (`min_scope="WRITE_SAFE"`)**
   - Call `write_incident_brief` only after live tool observations succeed. Confirm via `approval_callback`.
3. **Destructive Guardrail (`min_scope="POWER_USER", dangerous=True`)**
   - Never invoke `quarantine_endpoint` unless an endpoint is confirmed CRITICAL and operator confirmation is explicitly granted.
4. **Durable Session Continuation**
   - Resume the same `session_id` with `resume=True` to produce prioritized P0/P1/P2 remediation tasks without discarding prior tool observations.
