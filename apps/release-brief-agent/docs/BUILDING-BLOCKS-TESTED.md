# Building Blocks Tested

Status as of 2026-12-12 (kickoff). Honest split between **verified** and
**pending** — nothing below claims a run that did not happen.

## Verified so far

| Block | How | Result |
|---|---|---|
| Deterministic tool layer (app-owned) | `python -m unittest discover -s tests` | 5/5 pass: parsing, breaking-change flag, scope/hash capture, grouping, empty input |
| Changelog rendering | `render_changelog(examples/commits.txt, "v0.2.0")` | Correct sections incl. breaking-changes block |
| SDK API shape (docs) | OpenMinion Python SDK Quickstart for 0.1.25 | `Agent`, `@tool(min_scope="READ_ONLY", idempotent=True)`, `forced_tools`, `session_id`, `timeout_seconds`, `ProviderError`/`TurnTimeoutError` — code written against exactly this surface |
| Clean install 0.1.25 | Wheel downloaded single-connection from files.pythonhosted.org, sha256 `f3afb96c…dea21ce` matched PyPI JSON exactly, installed into local venv | Installed OK with all deps |
| Provider connection | `openminion setup --no-chat --provider openai --base-url <openai-compatible> --model free/qwen-3.8-max --check-provider` | Connection verified (note: VM `NO_PROXY` bracket entries break httpx URL parsing — override `NO_PROXY=localhost,127.0.0.1`) |
| Doctor check-turn | `openminion doctor --check-turn` | Ran; only warnings (identity profile, untrusted-content boundary) |
| Real model-backed run | `python src/agent.py --input examples/commits.txt --version v0.2.0 --out examples/brief-v0.2.0.md` | Exit 0, session `release-brief-demo`, brief + deterministic changelog in `examples/brief-v0.2.0.md` |
| Hackathon rules | Cortensor docs, Hackathon #5 page | Submission repo URL still "will be added"; checklist confirmed |

## Pending (blocked at kickoff, see What We Learned)

- Session continuity across two turns, typed output (`output_type`), and
  `run_stream` progress events — planned once the SDK runs here.
- Follow/star steps (OpenMinion + Cortensor on GitHub/X) and the Hackathon
  #5 submission PR — repo URL not yet published on the official page.

## Rough edges found already

1. **Install fragility on restricted networks:** pip's parallel fetches die
   behind a connection-cutting proxy with no SDK-side guidance; a documented
   single-connection / offline-wheel path would help hackathon VMs.
2. **Echo vs real run is easy to confuse** for first-time builders; the docs
   do warn about it, but a `doctor` verdict line like "echo: wiring only,
   not demo-valid" would prevent accidental fake demos.
