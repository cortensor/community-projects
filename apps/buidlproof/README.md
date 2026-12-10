# BuidlProof (`buidlproof`, v0.1.0, MIT)

**Cortensor Hackathon #5 submission.** This directory is the community-projects
catalog entry for BuidlProof. The standalone public repository is
https://github.com/Ajengayukusu/buidlproof and the DoraHacks submission is
https://dorahacks.io/build/52350. The demo video is in `demo/buidlproof_demo.mp4`
in this directory and on YouTube at https://www.youtube.com/watch?v=f6cxHoE66Ns.
`BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md` in this directory carry the
hackathon findings; the raw live-run evidence files live in the standalone
repository under `examples/`.

---

# BuidlProof

**Hackathon submissions make claims. BuidlProof checks them.**

BuidlProof is an agent that audits a submission's README against the actual
repository: test counts, feature claims, demo links, licence, and setup steps.
Every claim gets a verdict, PASS, FAIL, or NOT FOUND, with the file/line or
HTTP evidence that decided it. The output is a Markdown Proof Report a judge
can trust because each line points at proof.

Built on the [OpenMinion 0.1 Python SDK](https://www.openminion.com/docs/)
(`openminion==0.1.22`) for
[Cortensor Hackathon #5](https://dorahacks.io/hackathon/2418/detail).

![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue)
![OpenMinion 0.1.22](https://img.shields.io/badge/OpenMinion-0.1.22-orange)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

## Features

- Deterministic claim extraction from README prose
- Live link verification with real HTTP requests
- Delta tracking between repeat audits of the same repo
- Read-only audits with an approval gate for outside writes

## How it works

1. **Extract.** The README is parsed for checkable claims: test counts,
   feature bullets, links, licence mentions, setup steps and file references.
2. **Check.** One checker per category verifies each claim against the repo
   itself. Test claims are counted from real test files, licence claims are
   matched against the actual LICENSE file, links are fetched live.
3. **Report.** Verdicts are collected into a typed Pydantic `ProofReport`
   and rendered to Markdown. Nothing is a verdict unless evidence backs it.
4. **Remember.** Each audit is snapshotted (JSON plus an OpenMinion
   `MemoryBundle` export). The next audit of the same repo shows the delta:
   which claims were fixed, which regressed.

The checkers are plain deterministic functions. The same functions are also
exposed as OpenMinion `@tool`s, so with a provider key the OpenMinion agent
orchestrates them through its own tool loop, delegating per category to
bounded subagents. Without any key, the deterministic runner produces the
identical report.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Audit a public GitHub repo (cloned shallow, read-only) or a local folder:

```bash
python -m buidlproof audit https://github.com/andiPangeranm142/briefminion --out report.md
python -m buidlproof audit ./my-project --out report.md
```

Run the test suite (26 unit tests):

```bash
python -m pytest
```

Prove the OpenMinion SDK facade runs, no API key needed (echo provider,
isolated temporary config):

```bash
python -m buidlproof sdk-check
```

## Providers

| Provider | Env var | Role |
| --- | --- | --- |
| OpenRouter | `OPENROUTER_API_KEY` | Tool loop. The agent calls the checker tools and delegates per category. Default model `nvidia/nemotron-3-ultra-550b-a55b:free`, override with `BUIDLPROOF_OPENROUTER_MODEL`. |
| Cortensor Portal | `CORTENSOR_API_KEY` | No-tool summary turn only (`cortensor-portal`, model `oss-20b`, gateway `api.cortensor.app/v1`). The hosted Portal route does not expose tool calling, so it never runs the audit loop. |
| Echo | none | SDK wiring check via `buidlproof sdk-check`. |

Portal setup, when a key exists, follows the
[OpenMinion Cortensor provider guide](https://www.openminion.com/docs/examples/providers/cortensor/):

```bash
export CORTENSOR_API_KEY=<your key>
openminion setup --provider cortensor-portal --model oss-20b --no-chat
openminion doctor --check-turn
```

Add `--llm` to an audit to include the agent layer's summary next to the
deterministic report. Keys are read from the environment only, never from
source, and audits never write into the audited repo.

## Example Proof Reports

| Target | Report |
| --- | --- |
| BriefMinion (a Hackathon #5 entry) | [examples/briefminion-proof-report.md](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/briefminion-proof-report.md) |
| BuidlProof auditing itself | [examples/buidlproof-self-audit.md](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/buidlproof-self-audit.md) |
| Delta between two audits of one repo | [examples/delta-proof-report.md](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/delta-proof-report.md) |

Raw evidence from the live model-backed runs (OpenMinion agent, per-category
subagents, model `nvidia/nemotron-3-ultra-550b-a55b:free` via OpenRouter):

| Run | Raw results |
| --- | --- |
| Per-category live audit, 29 Nov 2026 (tests 2/2 PASS, setup 3/3 PASS via the LLM tool loop) | [examples/live-audit-2026-11-29.json](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/live-audit-2026-11-29.json) |
| Links retry, 29 Nov 2026 (blocked by the free-tier daily quota) | [examples/live-audit-links-retry-2026-11-29.json](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/live-audit-links-retry-2026-11-29.json) |
| Links retry, 30 Nov 2026 (3/5 verified live via the LLM tool loop, all PASS; 5/5 PASS on the deterministic engine) | [examples/live-audit-links-2026-11-30.json](https://github.com/Ajengayukusu/buidlproof/blob/main/examples/live-audit-links-2026-11-30.json) |

## Project layout

```
buidlproof/
  extract.py      README -> typed claims
  checkers.py     one deterministic checker per category
  tools.py        the same checkers as OpenMinion @tools
  agent.py        OpenMinion orchestrator, subagents, provider selection
  memory.py       audit snapshots, MemoryBundle export, delta
  permissions.py  read-only posture, approval gate for outside writes
  report.py       ProofReport -> Markdown
  cli.py          buidlproof audit / sdk-check
tests/            pytest suite
docs/             building-blocks-tested.md (SDK findings for the judges)
```

## Licence

Released under the MIT License. See [LICENSE](LICENSE).
