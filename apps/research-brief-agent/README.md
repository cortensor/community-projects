# Research Brief Agent — Cortensor Hackathon #5

A small, working agent built on the **OpenMinion 0.1 Python SDK**
(`openminion==0.1.22`). Give it one research question; it searches the web,
fetches the most relevant sources, and produces a structured brief whose
citations are **verified locally** — by deterministic code, not by the
model — against the pages it actually fetched during the run.

- **Source repository:** https://github.com/kustantograndius/cortensor-research-brief
- **DoraHacks BUIDL:** https://dorahacks.io/build/54858
- **Demo video (2:53, real model-backed run, 16 Dec 2026):** https://vimeo.com/1255687050
- **License:** MIT

## What the agent does

1. **Research (stage 1, tools + free text)** — an OpenMinion `Agent` with two
   decorated tools gathers sources: `brief_search` (web search, up to 6
   results) and `brief_fetch` (page download + readable-text extraction).
   Every fetched page is recorded in a **run-scoped source registry**.
   `brief_search` is in `forced_tools`, so the run must search before
   answering — it cannot answer from memory.
2. **Synthesis (stage 2, typed output)** — a second `Agent` run with
   `output_type=ResearchBrief` (Pydantic) restructures the gathered source
   texts into the brief schema: `question`, `summary`, `findings`
   (claim + `source_url`), `limitations`. The stages are separate on
   purpose: a single typed run after a long tool trajectory proved
   unreliable (see `docs/WHAT_WE_LEARNED.md`, Finding 4).
3. **Local verification (no model involved)** — plain Python checks every
   finding: was the cited URL actually fetched this run, and do the claim's
   content words overlap the fetched page text? Findings are labelled
   `SUPPORTED` (overlap ≥ 0.35), `PARTIAL` (≥ 0.15), `WEAK_OVERLAP`, or
   `SOURCE_NOT_FETCHED`. Anything the sources do not back is flagged, never
   silently trusted.

Outputs: the brief on stdout plus `output/brief.md` and `output/brief.json`
(brief + verification rows + source registry + run IDs).

## Demo evidence

- Demo question: "What is OpenMinion and what does it provide to agent builders?"
- Fresh demo run (16 Dec 2026): 1 search, 2 pages fetched, 5 findings,
  **5/5 locally verified SUPPORTED** (claim↔source overlap 0.46–0.90).
  Session `demo-20261216-a4`, research run
  `2290428f93f34a7dbae90d9c373f1ba0`, synthesis run
  `472a88c5540c4794ab98497b8dc8655a`. Full captured output is in the source
  repository under `evidence/`.
- `openminion doctor --check-turn` on the shipped config:
  **24 OK / 3 warn / 0 fail**, including a real turn smoke test.

## How to run it

```bash
git clone https://github.com/kustantograndius/cortensor-research-brief
cd cortensor-research-brief
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt
export GEMINI_API_KEY=<your key>
python research_brief.py "What is OpenMinion and what does it provide to agent builders?"
```

Requirements: Python 3.11+ (developed and tested on 3.12.3). The shipped
config targets Gemini's OpenAI-compatible endpoint with model
`gemini-3.5-flash-lite`; any other OpenMinion provider works by editing the
`providers` block in `.openminion/agents.json` — the agent code does not
change. No secret is stored in the repository: `api_key` fields ship empty
and the key is read from the `GEMINI_API_KEY` environment variable.

Exit codes: `0` success · `1` provider/timeout failure · `2` synthesis
output failed schema validation (raw text printed) · `3` research stage
fetched no sources.

## Submission notes

- SDK workflow explanation: `docs/SDK_WORKFLOW.md`
- Building Blocks Tested: `docs/BUILDING_BLOCKS_TESTED.md`
- What We Learned: `docs/WHAT_WE_LEARNED.md` (full log with reproduction
  steps in `docs/FEEDBACK-full.md`, mirrored from the source repo)

Submitted for Cortensor Hackathon #5. Solo builder: Cindy Livia
(@cindylivia), built with AI-assisted development (explicitly allowed by
the hackathon rules).
