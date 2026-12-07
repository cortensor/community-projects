# Bounty Scout

A small, working AI agent built with the **OpenMinion 0.1 Python SDK** for
**Cortensor Hackathon #5**.

Bounty Scout evaluates a crypto bounty/hackathon listing and produces a
structured fit report for a solo builder profile: payout, deadline, effort
estimate, and an honest 1-5 fit score. No hype, weak listings get low scores.

- **Standalone public repo:** https://github.com/theButcherARC/bounty-scout
- **DoraHacks submission (Build):** https://dorahacks.io/build/50049
- **Demo video:** 1-5 minute demo included in the DoraHacks Build above
  (demo.mp4, 106 seconds, a full evaluation run)
- **Working example:** `examples/sample-report.md` is a real report produced
  by the agent, and `scout.py` runs end to end as shipped.

## How it works

```
listing URL
    |
    v
fetch page text (plain Python, deterministic, zero model calls)
    |
    v
fact-extractor (bounded subagent, typed output: BountyFacts)
    |
    v
bounty-scout (main agent, typed output: FitReport)
    |  scores against the builder profile, session remembers past runs
    v
reports/<listing>.md
```

- **Delegation:** the main agent spawns a bounded `subagent()` child with its
  own instructions, Pydantic `output_type`, and a 240s timeout. The child does
  one focused job: turn page text into validated `BountyFacts`.
- **Typed outputs:** `BountyFacts` and `FitReport` are Pydantic models, so the
  report shape is guaranteed; invalid model replies raise and are retried.
- **Sessions:** `session_id="bounty-scout"` persists evaluation history in the
  local OpenMinion state DB; ask "what did we evaluate before?" in a later run.
- **Tools & permissions:** `fetch_page` is declared `idempotent` with
  `min_scope="network:read"`. The page fetch itself runs in plain Python for
  determinism (free-tier endpoints rate-limit multi-turn tool loops); the tool
  stays registered for live use. File writes stay in plain Python, outside the
  model loop, so the model can never write arbitrary files.

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "openminion==0.1.1"
```

Configure a model provider. Any OpenAI-compatible endpoint works:

```bash
# Free, no key needed (1 request / 30s):
export OPENAI_COMPATIBLE_API_KEY="none"
openminion setup --no-chat --provider custom-openai-compatible \
  --api-format openai-compatible --base-url https://text.pollinations.ai/openai \
  --model openai
```

Or use your own key with OpenAI / OpenRouter / Ollama (see
`openminion setup --help`). Clear IPv6 entries from `no_proxy` if your
HTTP client chokes on them (the script does this itself).

Verify the provider:

```bash
openminion doctor --check-turn
```

## Run

```bash
# uses the default example listing
python scout.py

# evaluate any listing URL
python scout.py https://superteam.fun/earn/listing/<slug>

# override the model
python scout.py --model="openai:gpt-4o-mini" <url>
```

Output: a `FitReport` printed to the console and saved as
`reports/<listing>.md`.

Example:

```
SCORE 3/5 - Decent content bounty, crowded field
```

## Project layout

```
scout.py            # agent: tools, subagent delegation, typed outputs, CLI
openrouter_proxy.py # local OpenAI-compatible proxy helper used in testing
examples/           # a real generated fit report (working example output)
reports/            # generated fit reports (created on first run)
.openminion/        # local SDK config + session state (git-ignored)
```

See `BUILDING_BLOCKS_TESTED.md` for the SDK blocks exercised and
`WHAT_WE_LEARNED.md` for product feedback for the OpenMinion team.

## License

MIT
