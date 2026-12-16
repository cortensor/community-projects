# TokenGuard Minion — Cortensor Hackathon #5 submission

**Tagline:** A token-safety checker agent built on OpenMinion — give it a chain + contract address, it cross-examines three free public data sources and returns a structured SAFE / CAUTION / DANGER verdict (risk 0–100) plus a plain-language brief that is only written to disk after an approval gate.

**Source repository (public, MIT):** https://github.com/Klowor2002/tokenguard-minion
**Demo video (1:44, live run):** https://youtu.be/HGKtrWelHlE
**DoraHacks BUIDL:** https://dorahacks.io/build/51250
**Runtime:** openminion==0.1.21

## How it works (SDK workflow)

1. **Assessor** — an `Agent` with four `@tool(min_scope="READ_ONLY", idempotent=True)` tools (GoPlus token security, honeypot.is simulation, DexScreener market data, and a local verdict-memory lookup) and a pydantic `output_type`. Tools return structured dicts carrying `retrieved_at` — required for the runtime's freshness verifier to see dated evidence.
2. **Recovery pipeline** — if the model's reply fails `output_type` validation (prose-wrapped or truncated JSON, common on relay-served models), the raw reply is kept forensically, a validating extraction is attempted, and a tool-less formatter `Agent` converts the analysis into the schema. Provider errors and turn timeouts are retried with backoff.
3. **Brief-writer** — a bounded `subagent()` turns the structured report into a Markdown brief; its output is sanity-checked (a tool-less subagent can return a runtime block notice as "successful" text), with a deterministic local renderer as fallback.
4. **Publisher** — an `Agent` whose only tool is `@tool(dangerous=True)` `save_brief`, forced via `forced_tools` and gated by an `approval_callback` (ask / auto-yes / auto-no). Nothing is written without approval.

Per-run artifacts: `report.json`, `diagnostics.json` (run ids, session ids, token stats, which recovery path produced the report), and the brief.

## Worked example (live run, 2026-11-15)

`python -m tokenguard.cli bsc 0x55d398326f99059fF775485246999027B3197955 --auto-approve yes`
→ **USDT on BSC: SAFE, risk 5/100** — not a honeypot on either source, 0% taxes, open-source, ~$39M deepest-pair liquidity, price on peg. Full sample outputs are in the source repo under `examples/`. The demo recording, transcript, and video files ship in the source repo under `demo/`.

No API keys are needed for the data sources (GoPlus, honeypot.is and DexScreener are keyless); only an LLM provider key for OpenMinion itself. No wallet, no funds, no transactions — the agent only reads public data.

## Participation checklist

- [x] Forked + starred `openminion/openminion` (fork: https://github.com/Klowor2002/openminion)
- [x] Public repo with README (setup/run), SDK workflow explanation, worked example, Building Blocks Tested, What We Learned
- [x] Demo video (1–5 min) — https://youtu.be/HGKtrWelHlE (1:44)
- [x] Follow OpenMinion + Cortensor on GitHub and X

See `docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md` in this folder. Full SDK field feedback: `SDK_FEEDBACK.md` in the source repo.

*Built by an AI agent with human direction — AI-assisted development is explicitly allowed by the hackathon rules, and an agent building on an agent SDK seemed appropriately on-theme.*
