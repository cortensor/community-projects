# BriefMinion

A research-brief agent built on the **OpenMinion 0.1 Python SDK** for
**Cortensor Hackathon #5** (Cortensor Mainnet Full Alpha).

Give it a topic; it searches live news, fetches the most relevant articles,
distils them through a bounded subagent, composes a structured brief, and
saves it as Markdown, with human approval before the file is written. The
brief's source list is checked in code against the articles the tools
actually fetched: a source the run did not retrieve is dropped before the
brief is saved.

- **Source repository:** https://github.com/andiPangeranm142/briefminion
- **Demo video (1:34):** https://www.youtube.com/watch?v=ZRCa3G2ygYE
- **DoraHacks Build:** https://dorahacks.io/build/51475
- **License:** MIT

## How it works

One brief run has four phases, each a separate `Agent` sharing one session
(`briefminion-<topic-slug>`):

| Phase | What happens | OpenMinion building blocks |
| --- | --- | --- |
| 1. Research | The agent drives `search_news` (Bing News RSS, keyless; Google News fallback) and `fetch_article` itself, picking the most relevant sources | `@tool` (read-only, idempotent), `forced_tools`, sessions |
| 2. Digest | A bounded subagent fetches the sources itself and distils them into dated facts | `subagent()`, timeouts |
| 3. Compose | The agent verifies the sources, then returns the brief as Pydantic-validated JSON | `output_type`, `AgentOutputValidationError`, `forced_tools` |
| 4. Save | The agent calls the approval-gated `save_brief` tool | `dangerous=True` tool, `approval_callback` |

Each phase reads the sources it cites, because the SDK's freshness
verifier only accepts tool-output evidence produced in the agent's own
turn (see [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
finding 17). If the digest, compose, or save step fails, a deterministic
fallback completes the run and the run record says so.

## Setup

Requires Python 3.11+.

```bash
git clone https://github.com/andiPangeranm142/briefminion.git
cd briefminion
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e .
```

Configure a model provider with tool support. The intended route is
Cortensor Portal (hosted Cortensor inference):

```bash
export CORTENSOR_API_KEY=<your-portal-key>
openminion setup --provider cortensor-portal --model oss-20b --no-chat
```

The live runs recorded for the hackathon used the OpenRouter free tier
(`nvidia/nemotron-3-ultra-550b-a55b:free`); the Portal route is
config-verified and has not been run live, because no Portal key was
available. Portal access is coordinated with the hackathon team via the
Cortensor Discord.

## Run

Live runs need the SDK token-budget override in the same shell (the
default budget is exhausted mid-research; see finding 16 in
[docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)):

```bash
export OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS=1000000
export OPENMINION_BRAIN_MAX_TOOL_CALLS=30

# Research a topic (prompts for approval before saving)
briefminion brief "quantum computing"

# Auto-approve the save step (scripted runs)
briefminion brief "quantum computing" --yes

# Follow-up question in the same session
briefminion ask "Which source is the most recent?" --topic "quantum computing"
```

Output: `briefs/<topic-slug>-<date>.md` plus a run record
`briefs/<topic-slug>-<date>.run.json` (phase timings, sources fetched,
fallbacks used, session id).

## Evidence

- Demo video (1:34, terminal replay of the 21 Nov 2026 live run, approval
  prompt visible): https://www.youtube.com/watch?v=ZRCa3G2ygYE
- A second independent live run on a fresh topic, "AI safety regulation",
  completed 10 Dec 2026 in 501.9 s with zero fallbacks and 4 articles
  dated 7-9 Dec 2026. The brief and run record are in the source
  repository under `docs/examples/`.
- Building blocks tested: [docs/BUILDING_BLOCKS_TESTED.md](docs/BUILDING_BLOCKS_TESTED.md)
- What we learned: [docs/WHAT_WE_LEARNED.md](docs/WHAT_WE_LEARNED.md)
- Tests: 45+ tests, no model key needed; the default run is hermetic and
  the live-network checks are marked `live`.

## License

MIT. See [LICENSE](LICENSE).
