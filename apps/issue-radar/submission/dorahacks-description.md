# DoraHacks submission — Issue Radar

**Hackathon:** Cortensor Hackathon #5 — OpenMinion 0.1 Python SDK
**Project:** Issue Radar — a repeatable issue-triage and release-notes agent for maintainers
**Build:** https://dorahacks.io/build/52977 · **PR:** https://github.com/cortensor/community-projects/pull/127

This file mirrors the text published on the Build page (last edited 2026-12-19).

## One line

Issue Radar turns OpenMinion's 179 open GitHub issues into a maintained triage
table — category, severity, area, duplicate candidate and a ready reply — in one
bounded SDK turn, stages every write for human approval, and remembers every
decision so the next run only looks at what changed.

## What it does

- Fetches open issues (public GitHub API, cached), filters out pull requests, and
  keys every decision by `(repo, issue, issue.updated_at)` in SQLite.
- Gives an OpenMinion agent one typed tool, `submit_triage`, whose arguments are a
  list of `TriageDecision` Pydantic models. The agent gets compact briefs plus
  deterministic TF-IDF duplicate candidates, and calls the tool once per batch.
- **Stages, never writes:** `submit_triage` stores the decision and stages `label`,
  `reply_draft` and `send_reply` proposals with status `staged`.
- **Human approval gate:** three gated write tools — `apply_label`,
  `write_reply_draft`, `send_reply` — are `min_scope="WRITE_SAFE"` (`apply_label`
  also `dangerous=True`) with `ask` rules in `config/agents.json`, so OpenMinion's
  ActionPolicy asks the turn's `approval_callback`. `allow_once` runs the handler
  exactly once (one-time grant, the next write asks again); `deny` records the
  proposal as `denied` and the handler never runs; no operator means nothing is
  applied. Each handler also refuses a proposal with no recorded `allow_once`
  approval for that tool (defence in depth). Nothing is posted to GitHub — "apply"
  writes a local label-plan row or a file under `artifacts/replies/` /
  `artifacts/outbox/`.
- Verifies the batch after the turn: missing issues get one narrow retry, and only
  then a transparent deterministic fallback (`source=fallback`, confidence 0.15).
- Renders `artifacts/triage-{run}.md` (severity table, P0/P1 replies, duplicates,
  run statistics, staged proposals, approval trail) and a JSON artifact with the
  full tool-call log.
- **Single-file interactive dashboard** `docs/index.html`: no CDN, no network
  request — filter by text / category / severity / approval status / needs-info /
  P0–P1, open a decision's evidence, follow each proposal through
  staged → applied / denied with the approval trail, and compare with a
  hand-written reference set.
- Drafts release notes from merged PRs with a second agent and a typed
  `submit_release_notes` tool; a bounded `subagent()` duplicate auditor.

## Why it is useful to OpenMinion / Cortensor builders

The repository it triages is the SDK under test. The labels it suggests
(`bug/feature/docs`, `P0–P3`, `runtime/providers/tools/config/brain`) match the
maintainers' own taxonomy, and the run report is designed to be read with coffee.
The same pattern applies to any Cortensor builder maintaining a repo: the agent is
a template for "read a queue, decide, stage, ask a human, record, report".

## OpenMinion 0.1 usage

`APIRuntime.from_config_path` · `Agent` · typed tools with nested Pydantic args
(`submit_triage`, `submit_release_notes`, `propose_label`) · `WRITE_SAFE` /
`dangerous` tool declarations with ActionPolicy `ask` rules and
`approval_callback` (allow-once grant vs deny) · sessions (stable per repo,
isolated per batch) · runtime memory + project memory · `subagent` · `Handoff`
(evaluated) · `runtime_posture` / `tool_inventory_report` diagnostics ·
`AgentRunResult.stats` for the run record. `output_type` was probed (P09): its
schema is never described to the model (#853), so the product uses a typed tool
contract instead.

## Building-block findings and feedback — 10 probes, re-verified on 0.1.22 / 0.1.24 / 0.1.25 / 0.1.26 / 0.1.27

38 offline tests are green on all five releases (0.1.27 re-run 2026-12-19;
per-release `38 passed` output in `evidence/verification/tests-matrix-2026-12-19.txt`). Three
defects still reproduce on 0.1.25, 0.1.26 and 0.1.27; two were fixed upstream in
0.1.25 and stay in the record with the failing verdicts they had on
0.1.22/0.1.24. Every result is stored with the release it came from
(`evidence/probes/versions/`). 0.1.27 changed none of the ten verdicts.

- **P10** — an imperfect optional `task_update` throws away a correct tool call
  (upstream #719). The model volunteers `task_update` (`operation: start` without a
  resolved `objective`, or a `user_quote` that does not match the latest message);
  the runtime validates it before the tool, answers "I could not safely update the
  task conditions…", and the tool never runs. Measured with three variants of one
  scripted turn: omitted → tool ran, valid → tool ran, invalid → dropped.
- **P09** — `output_type`'s schema is never described to the model (upstream #853).
  The model has to guess the JSON shape, and the console channel's agent-id prefix
  then breaks the JSON (#567).
- **P04** — two `@tool` functions may share one name in one Agent and silently
  shadow each other (upstream #918).
- **Fixed in 0.1.25, kept with their 0.1.22/0.1.24 verdicts:** a missing
  `default_channel` refused the turn even in `warn` mode (P02, #874 — fixed by
  PR #864), and a rejected turn poisoned the session id for good (P03).
- **Rough edges, not defects:** the `task_update` contract is stated three ways (the
  entry instruction asks for it, `@tool`'s `extra="forbid"` excludes it, declaring it
  is refused as a reserved argument) — a real turn carrying a valid value runs fine
  because the runtime repairs the payload (P07); `forced_tools` narrows the entry
  request to the forced tool and restores the full set on the next call (P08).
- **Also measured:** 6 model calls for a one-tool turn; tool schemas paid for twice
  (1 tool = 13,054 characters of request, 7 tools = 25,303); 402 and 413 arrive as
  the same opaque `ProviderError` with no retry hint; the runtime memory capsule
  truncates at 1,600 characters silently; diagnostics payloads are undocumented;
  `approval_callback` is only called for confirmation decisions, so it is not a
  universal audit hook.

Each finding with what it costs a builder, its upstream status and the fix we would
suggest is in one table — "The ledger" in `docs/WHAT_WE_LEARNED.md`. Block by block,
with a reproduction command per claim: `docs/BUILDING_BLOCKS_TESTED.md`. The
`task_update` proposal (`docs/PATCH_PROPOSAL.md`) stays a proposal, not a submitted
patch: #719 already covers the first-turn form, so the first step there is an
acknowledgement, not another issue.

## Demo

- **Video (1 min 32 s):** https://check.amerb.com/issue-radar/demo.mp4 — one unedited
  `./scripts/demo.sh --limit 1` run on the free tier (model waits compressed on
  screen), the report it wrote, and the probe suite re-run on 0.1.27. The 413 in the
  middle is the free tier's 16,000-character cap hitting the post-turn self-check
  after the decision was already stored; the report says so. Run footage recorded
  2026-12-02; probe panel and closing card re-rendered 2026-12-19.
- **Interactive dashboard (offline, single file):**
  https://check.amerb.com/issue-radar/index.html — also
  https://github.com/hhddyhiid/issue-radar/blob/main/docs/index.html and
  https://hhddyhiid.github.io/issue-radar/ (if Pages is on).
- **Approval gate demo (~3 s, offline):** `make demo-gate` — one scripted model turn
  through ActionPolicy gets allow_once ×2 (apply_label, write_reply_draft) and
  deny ×1 (send_reply); the same store renders the dashboard.

## Reproducibility

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
make demo-offline    # ~10 s, no network, no key: scripted model + bundled snapshot
make demo-gate       # ~3 s, offline: approval gate (allow once x2, deny x1) -> docs/index.html
make demo            # no API key: free OpenAI-compatible endpoint + throttle proxy
.venv/bin/pytest -q  # 38 offline tests, no model, no network
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 probes, ~10 s
```

The bundled `examples/snapshot.json` contains 12 real issues and 8 merged PRs
captured on 2026-12-02, so the demo runs offline and deterministically. Any
OpenAI-compatible provider (Cortensor Portal, OpenAI, Groq, Ollama) can replace the
free endpoint by editing `config/agents.json`.

## Honest limitations

- **Cortensor Portal / Gemma4 were not available** to this builder; the preset and
  config are included and the integration is a two-line change for someone with a
  key. No claim of Portal testing is made.
- The free tier caps a request at 16,000 characters, so **one issue per turn** is the
  measured operating limit for this toolset and this snapshot — a two-issue batch
  plus its tool result exceeds the cap. On a provider without that cap the intended
  command is `--limit 8 --batch-size 5`; that configuration has not been run here, so
  treat it as the design, not a result.
- Post-turn self-checks (judge/reflect) can hit that cap after the decisions are
  stored; the report says so instead of hiding it.
- The dashboard shows the three decisions of the recorded free-tier run (#922 from
  the model, #905/#913 transparent fallbacks) plus one offline scripted gate demo;
  it does not invent decisions for the other nine snapshot issues.

## Links

- Public repository: https://github.com/hhddyhiid/issue-radar
- Interactive dashboard (single file, offline): https://check.amerb.com/issue-radar/index.html
- Dashboard in the repo: https://github.com/hhddyhiid/issue-radar/blob/main/docs/index.html
- Demo video (1 min 32 s): https://check.amerb.com/issue-radar/demo.mp4
- Building blocks tested: https://github.com/hhddyhiid/issue-radar/blob/main/docs/BUILDING_BLOCKS_TESTED.md
- What we learned (the ledger): https://github.com/hhddyhiid/issue-radar/blob/main/docs/WHAT_WE_LEARNED.md
- Security boundary / threat model: https://github.com/hhddyhiid/issue-radar/blob/main/docs/SECURITY.md
- Patch proposal for the `task_update` discard: https://github.com/hhddyhiid/issue-radar/blob/main/docs/PATCH_PROPOSAL.md
- Pull request: https://github.com/cortensor/community-projects/pull/127
