# Status — `router-sentinel`

- **Current Version:** `0.1.0`
- **Status:** Working / Verified on Windows 11 + Python `3.11.9` + `openminion==0.1.26`
- **Test Suite:** `11 / 11` passing (`pytest -v`)
- **Live Real-Model Run:** Verified end-to-end against live HTTPS & Streamable HTTP Remote MCP targets (`https://b2b-x402-gateway.lushha21.workers.dev/health` and `/mcp`).

## Roadmap
- Add optional Prometheus / JSONL latency history diffing across durable OpenMinion sessions.
- Integrate Cortensor Portal / Gemma4 multi-miner latency consensus benchmarking once Portal API access is provisioned.
- Upstream proposed `min_scope` validation fix (`patches/0001-validate-tool-min-scope.patch`) to `openminion/openminion`.
