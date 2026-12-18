# SolGuard Minion

A grounded Solana due-diligence and pre-trade guard agent built on `openminion==0.1.27`.

Before a trader opens a swap, SolGuard Minion audits live on-chain and market data across 7 data arms, scores risk deterministically, verifies every number written by the LLM against raw tool outputs, renders a standalone HTML audit report, and gates Jupiter swap link generation behind an interactive OpenMinion policy approval prompt.

**Demo Video:** [Watch demo walkthrough on Google Drive](https://drive.google.com/file/d/1EllgNQRIaYpAQaHcUsLKwsxQN96Gnqc5/view)

---

## OpenMinion SDK Workflow

SolGuard Minion runs a 3-tool OpenMinion `0.1.27` agent loop that strictly separates live data fetching, LLM memo drafting, numeric verification, and swap link execution:

1. **`audit_solana_token`** (7-Arm Live Collector + Deterministic Risk Engine)
   - Resolves tickers (e.g. `BONK`) or raw Solana mint addresses (e.g. `4eDf52YYzL6i6gbZ6FXqrLUPXbtP61f1gPSFM66M4XHe`).
   - Queries CoinGecko Pro Onchain (spot price, FDV, market cap, top pools, 24h volume, holder concentration, 30-day OHLCV, metadata), Solana Mainnet RPC (`mintAuthority` and `freezeAuthority`), and Jupiter Swap quotes (`$1,000` USDC execution price and price impact).
   - Evaluates deterministic rules from `config/risk_rules.yaml` to score risk (`0-100`) and emit a guard verdict: `ALLOW`, `CAUTION`, or `BLOCK`.
2. **`verify_and_render_report`** (Numeric Grounding Verifier + HTML Renderer)
   - Checks every numerical claim in the LLM's cited memo (`[F01]`, `[RISK]`, etc.) against the raw fact ledger.
   - Renders a self-contained HTML report (`output/report_<token>.html`) with an SVG price chart, liquidity pool table, rule-by-rule risk card, and a `Grounding Audit` badge.
   - Automatically suppresses the swap button inside the HTML report whenever the verdict is `BLOCK`.
3. **`issue_jupiter_swap_link`** (Policy-Gated Action)
   - Protected by OpenMinion's interactive policy approval gate (`[y/N]`).
   - Only issues the non-custodial Jupiter link (`https://jup.ag/swap?sell=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v&buy=<MINT>`) after explicit human approval.

---

## Working Examples & Verified Runs

| Token | Input | Risk Score | Verdict | Triggered Highlights | Verifier | Approval Gate |
|---|---|---|---|---|---|---|
| **BONK** | Ticker (live API, OpenRouter) | `10/100 (LOW)` | `ALLOW` | All 7 arms active, mint/freeze revoked | `15/15 PASS` | Approved (`y`) -> Jupiter link issued |
| **SOON** | Raw Mint `4eDf...4XHe` (live API, OpenRouter) | `85/100 (CRITICAL)` | `BLOCK` | Active mint authority (+25), 95.27% top-10 holders (+25), +23.32% Jupiter quote gap (+20), GT score 47.0 (+15) | `19/19 PASS` | Denied (`N`) -> Tool halted & swap button suppressed |
| **JUP** | Offline Fixture (`--local-sim`) | `25/100 (LOW)` | `ALLOW` | Zero API quota, full OpenMinion loop in `2.65s-2.90s` | `12/12 PASS` | Auto-deny / allow verified |

---

## Quickstart

### 1. Install

```bash
cd apps/solguard-minion
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Zero-Quota Offline Smoke Test (No API Keys or Setup Required)

Runs the full OpenMinion `0.1.27` agent loop, tool registry, interactive policy gate, numeric verifier, and HTML renderer on a fresh clone in under 3 seconds:

```bash
python main.py audit JUP --local-sim --fixture-data --swap-link --approval ask --session demo-sim --open
```

### 3. Live Solana Audit

Export API keys in your shell (see `.env.example`):

```powershell
$env:COINGECKO_API_KEY = "your-coingecko-pro-key"
$env:OPENROUTER_API_KEY = "your-openrouter-key"  # only needed with --openrouter
```

Run a live audit on a low-risk ticker or a raw Solana contract address:

```bash
# Low-risk ticker (OpenRouter)
python main.py audit BONK --openrouter --model openai/gpt-4.1-mini --swap-link --approval ask --open

# High-risk contract address (SOON)
python main.py audit 4eDf52YYzL6i6gbZ6FXqrLUPXbtP61f1gPSFM66M4XHe --openrouter --model openai/gpt-4.1-mini --swap-link --approval ask --open

# Cortensor Portal (default OpenMinion provider)
python main.py audit BONK --swap-link --approval ask --open
```

### 4. Run Telemetry & Diagnostics

```bash
python main.py diagnostics
```

---

## Building Blocks Tested

- **Agent Execution & `@tool` Registry:** Completed `2/2` live end-to-end runs on OpenRouter (`openai/gpt-4.1-mini`) plus deterministic runs on `--local-sim`.
- **Policy Approval Gate (`require_confirm`):** Paused before `issue_jupiter_swap_link`, showed exact arguments and risk verdict, ran on `y`, and halted cleanly on `N`.
- **Sessions & SQLite State:** Isolated `--session` runs worked; added a fallback config initializer in `runtime_profiles.py` so fresh clones run cleanly when `.openminion/agents.json` is absent.
- **Cortensor Portal & Gemma4:** Tested live against `https://api.cortensor.app/v1` (`gemma4`). Across `3` logged SolGuard Portal runs, `0/3` completed the full 3-tool pipeline (`2/3` stopped after `entry` with `0` tools executed, and `1/3` executed `audit_solana_token` then failed in `act` iteration 2 with `EMPTY_PROVIDER_RESPONSE`). Full end-to-end live runs were therefore verified on OpenRouter (`openai/gpt-4.1-mini`), with all Portal traces preserved.
- **Diagnostics & Telemetry:** Inspected both `main.py diagnostics` and OpenMinion's own `telemetry.db` (`chat.phase_timing`, `llm.call.completed`, `brain.*` events) to trace exact phase timings and failure causes.

## What We Learned & Upstream OpenMinion Issues

We tested `openminion==0.1.27` against Cortensor Portal (`gemma4`) and opened three upstream issues with full redacted `telemetry.db` traces:

1. **Freshness entry fallback latency on `gemma4`** ([openminion#1277](https://github.com/openminion/openminion/issues/1277)): Stock `0.1.27` does not always call `classify_request_freshness`, but when `gemma4` omits a valid typed entry freshness contract, `brain.freshness.entry_fallback` (`missing_or_invalid_contract`) fires and added `67.95s` (ending in `PROVIDER_ERROR`) on top of a `103.92s` `entry` call.
2. **Task-context rejection on `entry`** ([openminion#1279](https://github.com/openminion/openminion/issues/1279)): In the stock run (`solguard-live-1`), `gemma4` actually emitted `audit_solana_token` (`finish_reason="tool_calls"`), but `brain.task_context.rejected` (`invalid_or_missing_update`) rerouted the turn to clarification before any tool executed.
3. **Provider output ceiling in `act` iteration 2 & fail-closed closure design** ([openminion#1278](https://github.com/openminion/openminion/issues/1278)): Re-checking `telemetry.db` for `solguard-live-3` showed the `157.59s` `ProviderError` (`EMPTY_PROVIDER_RESPONSE` / `EMPTY_PAYLOAD`) occurred during `act` iteration 2 when `gemma4` hit `completion_tokens=768`, before closure judging ran. Maintainers also confirmed that fail-closed `act_closure_unverified` is intentional in `v0.1.27`.

Passing `--strict-sdk` disables our local experimental shim (`solguard/openminion_compat.py`) to reproduce stock `0.1.27` behavior. Full phase-level `telemetry.db` breakdowns are in [`docs/SDK_FINDINGS.md`](docs/SDK_FINDINGS.md).

---

## External Dependencies & Disclosure

- **OpenMinion SDK:** `openminion==0.1.27` (core runtime, tool registry, approval gate, sessions).
- **CoinGecko Pro Onchain API:** Live Solana token price, pools, holders, metadata, and 30-day OHLCV (requires `COINGECKO_API_KEY`; bypassed in `--fixture-data` mode).
- **Solana Mainnet RPC:** Public JSON-RPC (`mintAuthority` and `freezeAuthority` checks; configurable via `SOLANA_RPC_URL`).
- **Jupiter Swap API:** Live `$1,000` USDC pre-trade execution quote and non-custodial swap URL generation (no wallet keys or signing).
- **LLM Backends:** Cortensor Portal (`gemma4`), OpenRouter (`--openrouter`), or zero-quota offline simulator (`--local-sim`).

## License

MIT License. See [LICENSE.md](LICENSE.md).
