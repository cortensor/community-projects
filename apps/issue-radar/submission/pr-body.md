## Summary

Adds `apps/issue-radar` (v1.1.0, MIT) — an issue-triage and release-notes agent built on the OpenMinion 0.1 Python SDK — for Cortensor Hackathon #5. **38 offline tests** and ten deterministic SDK probes; the probes were re-verified on 0.1.24 → **0.1.27** (0.1.27 last on 2026-12-19) and every result is recorded with the release it came from.

- **Public repository:** https://github.com/hhddyhiid/issue-radar
- **Interactive dashboard (single file, offline, no CDN):** https://check.amerb.com/issue-radar/index.html — also `apps/issue-radar/docs/index.html`
- **Demo video (1 min 32 s):** https://check.amerb.com/issue-radar/demo.mp4 — the same file is committed here at `apps/issue-radar/demo/issue-radar-demo.mp4`
- **DoraHacks build:** https://dorahacks.io/build/52977
- **Building Blocks Tested:** `apps/issue-radar/docs/BUILDING_BLOCKS_TESTED.md`
- **What We Learned (the ledger):** `apps/issue-radar/docs/WHAT_WE_LEARNED.md`
- **Security boundary / threat model:** `apps/issue-radar/docs/SECURITY.md`
- **Patch proposal for the `task_update` discard:** `apps/issue-radar/docs/PATCH_PROPOSAL.md`

The full source, tests, probes, dashboard and recorded evidence are inside `apps/issue-radar/`, so the app can be read and run from this repository without leaving GitHub.

**Verifying in three steps (~2 minutes, no API key):** `git clone https://github.com/hhddyhiid/issue-radar && cd issue-radar`, then `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"`, then `.venv/bin/pytest -q` (38 tests) and `PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py` (10 probes). The probe command prints one verdict per building block and stores the `openminion` version next to the results.

## What it does

Issue Radar turns a repository's open issues into a maintained triage table — category, severity, area, duplicate candidate and a ready reply — in one bounded SDK turn, records every decision in SQLite keyed by `(repo, issue, issue.updated_at)`, and renders a Markdown report a maintainer can act on. A second agent drafts release notes from merged PRs. The next run only looks at issues that changed.

- **Staged proposals.** `submit_triage` stores the decision and stages `label`, `reply_draft` and `send_reply` proposals with status `staged`; triage itself applies nothing.
- **Human approval gate.** Three gated write tools — `apply_label`, `write_reply_draft`, `send_reply` — are declared `min_scope="WRITE_SAFE"` (`apply_label` also `dangerous=True`, all `idempotent=False`) and carry `ask` rules in `config/agents.json`, so OpenMinion's ActionPolicy answers `REQUIRE_CONFIRMATION` and calls the turn's `approval_callback`:
  - `allow_once` → OpenMinion creates a one-time grant (`max_uses=1`), the handler runs once, the proposal becomes `applied`; the next write asks again;
  - `deny` → "Confirmation denied. The action was not run." — the handler never runs, the proposal is recorded `denied` with an approval event;
  - no operator → nothing is applied.
  Nothing is posted to GitHub: applying writes a local label-plan row or a file under `artifacts/replies/` / `artifacts/outbox/`. `tests/test_approval_gate.py` drives real `Agent.run` turns against a mock provider for all three paths; each handler also refuses a proposal with no recorded `allow_once` answer for that tool (defence in depth). `evidence/verification/tests-matrix-2026-12-19.txt` shows `38 passed` on 0.1.22, 0.1.24, 0.1.25, 0.1.26 and 0.1.27.
- **Single-file interactive dashboard** `docs/index.html` (inline CSS/JS, data embedded as JSON, no CDN or network request): filter by text / category / severity / approval status / needs-info / P0–P1; open a decision's evidence; follow each proposal through staged → applied / denied with the approval trail; compare with the hand-written reference set. Rendered by `make demo-gate` (`scripts/demo_gate.py`) or `issue-radar dashboard` from the same SQLite store.
- Verifies the batch after the turn: missing issues get one narrow retry, and only then a transparent deterministic fallback (`source=fallback`, confidence 0.15).
- Offers a bounded `subagent()` duplicate auditor and a typed `submit_release_notes` tool.

## OpenMinion 0.1 SDK workflow

`APIRuntime.from_config_path` → `Agent(...)` + `run()` → one typed tool (`submit_triage`) → store reconciliation with one narrow retry, then an explicit fallback (`source=fallback`) → `render_triage_report`. Plus `subagent()` (duplicate auditor), stable per-repository sessions, runtime + project memory, `WRITE_SAFE`/`dangerous` tool declarations with ActionPolicy `ask` rules and `approval_callback` (allow-once grant vs deny), `runtime_posture` / `tool_inventory_report` diagnostics and `AgentRunResult.stats`. `output_type` was probed (P09) and replaced by a typed tool argument, because its schema is never described to the model (#853).

## Findings — three defects still reproduce on 0.1.25, 0.1.26 and 0.1.27

- **P10 — an imperfect optional `task_update` throws away a correct tool call (upstream #719).** The model volunteers `task_update` (`operation: start` without a resolved `objective`, or a `user_quote` that does not match the latest message); the runtime validates it before the tool, answers "I could not safely update the task conditions…", and the tool never runs. Measured with three variants of one scripted turn on 0.1.22, 0.1.24, 0.1.25, 0.1.26 and 0.1.27: omitted → tool ran, valid → tool ran, invalid → dropped.
- **P09 — `output_type`'s schema is never described to the model (upstream #853).** The model has to guess the JSON shape; once it answers, the console channel's agent-id prefix breaks the JSON (#567).
- **P04 — two `@tool` functions may share one name in one Agent and silently shadow each other (upstream #918).**

Fixed upstream in 0.1.25 and kept in the record with the verdicts they had on 0.1.22/0.1.24: a missing `default_channel` refused the turn even in `warn` mode (P02, #874 — fixed by PR #864), and a rejected turn poisoned the session id for good (P03).

Rough edges, not defects: the `task_update` contract is stated three ways and a tool that declares the key is refused before any model call, while a real turn carrying a valid value runs — the runtime repairs the payload before dispatch (P07); `forced_tools` narrows the entry request to the forced tool and restores the full set on the next call (P08).

Also measured: six model calls for a one-tool turn; tool schemas paid for twice (1 tool = 13,054 characters of request, 7 tools = 25,303); 402 and 413 arrive as the same opaque `ProviderError`; the runtime memory capsule truncates at 1,600 characters silently; diagnostics payloads are undocumented; `approval_callback` is only called for confirmation decisions (an `auto` rule skips it), so it is not a universal audit hook; `action_policy.mode: "auto"` maps to `enforce_safe`, so every non-READ tool needs confirmation unless an exact-tool `auto` rule matches.

**Correction to an earlier version of this description:** it said the injected `task_update` makes every entry tool call fail validation. That was wrong, and we withdrew it on 2026-12-12 — a valid `task_update` in a real turn does not stop the tool. The defect is the discarded-call path above.

## Demo and reproducibility

```
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
make demo-offline   # whole pipeline against a scripted model, ~10 s, no network, no key
make demo-gate      # ~3 s, offline: real ActionPolicy + approval_callback (allow_once x2, deny x1) -> docs/index.html
make demo           # the same pipeline with a real model on the free tier, 4-6 min, no API key
.venv/bin/pytest -q # 38 offline tests (green on 0.1.22, 0.1.24, 0.1.25, 0.1.26, 0.1.27)
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # 10 probes, ~10 s
```

The bundled `examples/snapshot.json` holds 12 real issues and 8 merged PRs captured on 2026-12-02, so the offline demo is deterministic. The 1 min 32 s recording is one unedited `./scripts/demo.sh --limit 1` run on the free tier (model waits compressed and labelled), the report it wrote, and the probe suite re-run on 0.1.27; the 413 in the middle is the free tier's 16,000-character cap hitting the post-turn self-check after the decision was already stored, and the report says so.

## Submission checklist

- [x] Public source repository and README with setup and run instructions
- [x] Short explanation of the OpenMinion SDK workflow
- [x] One working example and a 1-5 minute demo video
- [x] Building Blocks Tested note
- [x] What We Learned note with actionable product feedback

## Notes and limitations

- **Cortensor Portal / Gemma4 were not available to this builder.** The preset is included and marked untested; no claim of Portal testing is made.
- The free tier caps a request at 16,000 characters, so on it **one issue per turn** is the measured operating limit for this toolset and snapshot — a two-issue batch plus its tool result exceeds the cap. On a provider without that cap the intended command is `--limit 8 --batch-size 5`; that has not been run here.
- `Handoff` is evaluated but not wired: upstream #774 makes the delegated run unbounded.
- The `task_update` proposal in `docs/PATCH_PROPOSAL.md` stays a proposal, not a submitted patch: #719 already covers the first-turn form, so the first step there is an acknowledgement.
- The dashboard shows the three decisions of the recorded free-tier run (#922 model, #905/#913 fallbacks) plus one offline scripted gate demo; it does not invent decisions for the other nine snapshot issues.
