# bounty-hit-rate-radar

An [OpenMinion](https://github.com/openminion/openminion) 0.1 agent that answers one
question for a zero-capital, non-KYC solo operator: **which open bounty is worth a
pull request today?**

Bounty feeds are full of issues that cannot pay: archived repos, collections that
only aggregate links, repos where hundreds of pull requests wait and almost none
merge, and programs that ask for identity documents before money moves. Sorting
them by hand costs hours and still picks badly.

This agent applies deterministic payout gates first, then spends model judgement
only on the candidates that survived, and writes a ranked shortlist with the
evidence behind every row.

- Source: https://github.com/simsue-labs/minion-bounty-radar (MIT)
- Live page (latest run): https://simsue-radar.simsuelabs.workers.dev/
- Demo video: (linked at submission time)
- Runs on a real model: an OpenAI-compatible endpoint (Cloudflare Workers AI
  gateway or any provider with `base_url` overridden).

## How it uses OpenMinion

| Block | Use |
| --- | --- |
| `Agent` | one bounded ranking turn per run |
| Tools | three `@tool(min_scope="READ_ONLY")` GitHub readers + one write tool |
| Permissions | the write tool goes through `approval_callback`; reads do not |
| Structured output | `output_type=Shortlist` (pydantic) for the ranking |
| Sessions | one `session_id` per run, `resume=True` to continue it |
| Diagnostics | run `stats` (calls, tokens) written into the report |

## Run it

```bash
python -m pip install -e .
python -m bounty_radar.config --out .openminion/agents.json \
  --base-url https://your-openai-compatible/v1 --model <model> --api-key-env YOUR_KEY
export GITHUB_TOKEN=...            # raises the GitHub search rate limit
python -m bounty_radar gates --limit 12        # deterministic, no model
python -m bounty_radar run --limit 10 --out-dir runs/latest
```

The full run writes `runs/latest/report.md` and `report.json`.

## Status

Working, with a documented provider requirement: the action turn assembles a
~22k-character request, so the endpoint must accept that size. Details and
measurements are in `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`.
