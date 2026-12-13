# Title

[Hackathon #5] feat(apps): add openminion-gauntlet (v0.1.0, Apache-2.0, openminion==0.1.26)

# Body

## Summary
- **App:** `apps/openminion-gauntlet/` (`v0.1.0`, Apache-2.0)
- **OpenMinion SDK:** `openminion==0.1.26`
- **Standalone repo:** https://github.com/codeswithroh/openminion-gauntlet
- **Live snapshot (no install):** https://openminion-gauntlet.vercel.app (dashboard at `/app`)
- **Demo video:** <link>
- **DoraHacks BUIDL:** <link>

## What it does
Gauntlet tells an OpenMinion builder which building blocks work on their model before they ship, and turns each failure into a deduplicated bug report.

1. **36 probes over all 10 building blocks.** Each one checks a side effect a model cannot fake: a canary only the tool knows, a file on disk, a request count, the exception type, the prompt size on the wire.
2. **Six targets from one command:** Cortensor Portal, Groq gpt-oss-20b (same weights as Portal), gpt-oss-120b, Qwen, Gemini 3.5 Flash-Lite, Gemma 4 31B, plus an offline echo target for CI.
3. **Quota hits are `error`, never `fail`.** `gauntlet run --retry <run>` finishes a run in place as free-tier quota returns.
4. **Triage is four OpenMinion agents:** an investigator with read-only `@tool`s and the `gauntlet-triage` skill, a classifier that records a typed verdict, a reviewer `subagent`, and a publisher gated by `approval_callback`. It searches the 350+ existing OpenMinion issues before calling anything new.

## Findings (details in WHAT_WE_LEARNED.md)
- **Original bug 1:** `skill test` tells authors to add `## Goal`, then reports `## Goal` missing. Issue [#1203](https://github.com/openminion/openminion/issues/1203), fix PR [#1205](https://github.com/openminion/openminion/pull/1205).
- **Original bug 2:** Gemma 4's `<thought>` reasoning leaks into `result.text`, because the SDK strips only `<think>` blocks. Seen in 8 of 36 probes. Issue [#1204](https://github.com/openminion/openminion/issues/1204), fix PR [#1206](https://github.com/openminion/openminion/pull/1206).
- On Gemini, a reply listed the same non-idempotent tool call twice and both ran. An approved `Handoff` ran the peer, then its answer was paraphrased away.
- A tool-less Agent sends about 45 KB per request (8 control tools and a 17 KB system prompt). That is over Groq's 8,000 tokens-per-minute free tier, so every tool-less call returns HTTP 413. Attaching one SDK tool drops it to 11 KB (#1074).
- One full suite costs more than Groq's 200,000 tokens-per-day free quota on any single model.
- Three runtime fallbacks replace the model's answer with fixed text and still report `run_state="completed"` (#719/#927, #726/#809, #1021).
- `output_type` validates the reply but never sends the schema to the provider (#1024). On gpt-oss-120b the model then invents a `json` tool, and Groq rejects the call with 400.

## Submission checklist
- [x] Public source repo and README with setup and run steps (`README.md`, "Quick start")
- [x] Short explanation of the OpenMinion SDK workflow (`README.md`, "The workflow" and "OpenMinion SDK usage")
- [x] One working example (`gauntlet run --target echo`, no key) and a demo video (link above)
- [x] Building Blocks Tested note (`BUILDING_BLOCKS_TESTED.md`, generated from real runs)
- [x] What We Learned note (`WHAT_WE_LEARNED.md`)
- [x] Tests: 43 offline tests plus the echo suite, CI on Python 3.11 and 3.12
- [x] Gemma 4 run (`gauntlet run --target gemma`, 25 of 36 pass)

## Try it
```bash
cd apps/openminion-gauntlet
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
gauntlet run --target echo     # no key, about 10 seconds
pytest -q
```
