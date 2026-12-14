# PR Saring — a PR review agent built with the OpenMinion 0.1 SDK

**Cortensor Hackathon #5 entry** (DoraHacks, deadline 19 Dec 2026).

PR Saring reviews a GitHub pull request: it reads the metadata, files and
diff, recalls its own past reviews of the same repo, reasons over the
change with a model, and returns a structured verdict —
`approve` / `request-changes` / `comment` — with severity-graded findings.
By default it only reads and writes a local report. With `--post` it can
also post the review as a PR comment, but that step is a `dangerous` tool:
the OpenMinion approval callback asks a human first.

## How it works

Two agents, two jobs (delegation by design):

| Agent | Tools | Writes |
|---|---|---|
| **Investigator** | `get_pr`, `list_pr_files`, `get_pr_diff`, `recall_past_reviews`, `submit_review` (forced) | nothing — the verdict is captured in-process |
| **Publisher** (only with `--post`) | `post_review_comment` (`dangerous=True`, forced) | one GitHub comment, only after human approval |

The CLI then writes `runs/<owner>-<repo>-pr<N>/review.md` and
`review.json`, and records the verdict in `memory.json` so the next
review of the same repo can recall it. Both agents share one OpenMinion
session per PR (`pr-saring-<owner>-<repo>-pr<N>`), so a re-review
continues the same conversation.

## Quick start

```bash
git clone https://github.com/Harwansyah/pr-saring
cd pr-saring
./run.sh review OpenMinion/openminion 123
# review.md + review.json land in runs/OpenMinion-openminion-pr123/
```

Post the review as a comment (asks for approval first):

```bash
./run.sh review OpenMinion/openminion 123 --post
```

## Model provider

The SDK needs an OpenAI-compatible endpoint. Configure with env vars:

| `PR_SARING_PROVIDER` | Endpoint | Key |
|---|---|---|
| `pollinations` (default) | `https://text.pollinations.ai/openai`, model `openai` | none — free tier, 100 replies/day per IP; **tool-calling requests currently 402 on this shared IP** |
| `openrouter` | `https://openrouter.ai/api/v1`, model `nvidia/nemotron-3-ultra-550b-a55b:free` | free OpenRouter key (`OPENAI_COMPATIBLE_API_KEY`) — **recommended** |
| `github-models` | `https://models.github.ai/inference`, model `openai/gpt-4.1-mini` | `GITHUB_TOKEN` or `gh auth token` |
| `local` | `http://127.0.0.1:8080/v1` | none |
| `custom` | `PROVIDER_BASE_URL` + `PROVIDER_MODEL` | `PROVIDER_API_KEY` |

```bash
PR_SARING_PROVIDER=github-models ./run.sh review OpenMinion/openminion 123
PROVIDER_BASE_URL=https://openrouter.ai/api/v1 PROVIDER_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free \
  OPENAI_COMPATIBLE_API_KEY=sk-... ./run.sh review OpenMinion/openminion 123
```

The key is read from the environment at run time and is never written to
disk; `agents.json` is generated locally by `run.sh` and is git-ignored.

## Project layout

```
src/pr_saring/
  cli.py      argument parsing, env sanitising, run record
  agent.py    investigator + publisher orchestration, approval callback
  tools.py    OpenMinion tools (read / submit / dangerous post)
  github.py   gh-CLI helpers, evidence pack, diff cap, comment render
  models.py   pydantic PRReview schema (the structured verdict)
  memory.py   memory.json load/save/recall/record
  report.py   review.md + review.json writer
  config.py   provider presets -> agents.json builder
tests/        offline unit tests (no model, no network)
docs/         BUILDING_BLOCKS_TESTED.md, WHAT_WE_LEARNED.md
demo/         demo video + transcript (once recorded)
```

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Demo

`demo/pr-saring-demo.mp4` (1–5 min) shows a live run against a real
open PR on `OpenMinion/openminion`, including the approval prompt for the
`--post` step. See `demo/TRANSCRIPT.md` for the narration.

## Known limitations

- The default Pollinations free tier answers plain requests but returns
  402 for tool-calling requests on this shared egress IP; on a shared VM
  that limit can already be spent. Use `openrouter` (free key) or
  `github-models` for reliable runs.
- freeopenaiapikey.com refuses every request with a bogus 403; not used.
- The SDK's HTTP layer (httpx) fails when `no_proxy` contains bracketed
  IPv6 entries (`InvalidURL: Invalid port: ':1]'`); `run.sh` and the CLI
  unset `no_proxy`/`NO_PROXY`. See `docs/WHAT_WE_LEARNED.md`.
- The diff is capped at 12,000 chars by default; huge PRs are reviewed
  from the file list + a truncated diff, and the report says so.

## License

MIT — see `LICENSE`.
