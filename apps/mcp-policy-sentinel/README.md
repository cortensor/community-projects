# MCP Policy Sentinel (`mcp-policy-sentinel`)

A local-first **MCP configuration security & token-budget audit agent** built on the **OpenMinion 0.1 Python SDK (`openminion==0.1.25`)** for **Cortensor Hackathon #5**.

- **License:** MIT
- **SDK Verified:** `openminion==0.1.25` (Python 3.11+)
- **Building Blocks Matrix:** [`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md)
- **Actionable SDK Findings & Feedback:** [`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md)
- **Live Model-Backed Evidence (`0.1.25`):** [`docs/evidence/`](docs/evidence/)

---

## What It Does

Developers routinely attach 6–12 Model Context Protocol servers to coding agents without noticing plaintext database credentials, root filesystem mounts (`"/"`), or 20,000+ tokens of idle tool schemas loaded on every turn.

`mcp-policy-sentinel` provides a deterministic offline scanner plus a guarded **OpenMinion 0.1.25** multi-agent workflow:

1. **`mcp-policy-sentinel scan <config.json>`** — fast offline audit detecting hardcoded secrets, root `/` filesystem mounts, and per-server schema token overhead, outputting a hardened `.mcp.json` unified diff preview (e.g., **21,865 -> 7,015 schema tokens, saving ~14,850 tokens**, and **5 -> 0 HIGH-severity findings** on `samples/vulnerable-mcp.json`).
2. **`mcp-policy-sentinel audit <config.json>`** — runs a real model-backed OpenMinion `0.1.25` multi-agent workflow:
   - **`SentinelAuditor`** (`agent_id="sentinel"`) executes read-only `@tool` inspections (`scan_mcp_config`, `diff_hardened_config`) and declares a `Handoff` to `PatchArchitect`.
   - **`PatchArchitect`** (`agent_id="patch_architect"`) drafts and attempts `write_hardened_config` (`dangerous=True`), strictly gated by OpenMinion's `approval_callback`:
     - **Default (`--approve-write` omitted):** mutating write is **denied** (`output_written: false`, disk untouched).
     - **Explicit operator approval (`--approve-write`):** mutating write is **approved** (`output_written: true`, hardened config written).
   - Persists baseline audit metrics via OpenMinion's portable **`MemoryBundle`** (`memory_bundle.v1`) and verifies execution directly from OpenMinion's read-only SQLite **`telemetry.db`** (`535` recorded events in live run).
3. **`mcp-policy-sentinel probe-sdk`** — reproduces documented `openminion==0.1.25` SDK findings offline with zero model calls.

---

## Live Model-Backed Evidence (`openminion==0.1.25`)

Verified live against `@cf/meta/llama-3.3-70b-instruct-fp8-fast` via an OpenAI-compatible endpoint (zero mocks):

| Run | Mode | LLM Calls (T1 / T2) | Tool Calls (T1 / T2) | Tool Errors | `write_hardened_config` | `output_written` | SQLite Telemetry Events |
|---|---|---:|---:|---:|---|---|---:|
| `2026-12-10-deny-run.json` | Default Guardrail (Deny) | 5 / 5 | 2 / 1 | 0 | **DENIED** (`denied_by_default_guardrail`) | **`false`** | **535** |
| `2026-12-10-approve-run.json` | `--approve-write` | 6 / 6 | 2 / 2 | 0 | **APPROVED** (`operator_approved_write`) | **`true`** | **550+** |

---

## Quick Start

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 1. Run full offline + loopback E2E test suite (7 tests, no API key required)
.venv/bin/pytest -v

# 2. Fast offline static scan + unified diff
.venv/bin/mcp-policy-sentinel scan samples/vulnerable-mcp.json

# 3. Reproduce documented OpenMinion 0.1.25 SDK probe offline
.venv/bin/mcp-policy-sentinel probe-sdk

# 4. Run live OpenMinion 0.1.25 multi-agent audit with any OpenAI-compatible provider
export OPENAI_API_KEY="your-api-key"
export OPENAI_BASE_URL="https://api.openai.com/v1"
export OPENAI_MODEL="gpt-4.1-mini"

# Default: mutating write blocked by approval_callback
.venv/bin/mcp-policy-sentinel audit samples/vulnerable-mcp.json --apply-output /tmp/hardened.json

# Explicit approval: writes hardened config after diff preview
.venv/bin/mcp-policy-sentinel audit samples/vulnerable-mcp.json --apply-output /tmp/hardened.json --approve-write
```

---

## Demo Video

A 1080p walkthrough demonstrating `pytest` (7/7), offline static scanning, live OpenMinion `0.1.25` Llama 3.3 70B runs (Deny vs Approve write gate), and SQLite `telemetry.db` verification is attached to the project release:
- **Standalone Repo:** https://github.com/tunansong06-png/mcp-policy-sentinel
- **Demo Video (MP4):** https://github.com/tunansong06-png/mcp-policy-sentinel/releases/tag/v0.1.0
