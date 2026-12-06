# 2026-12-06: re-run on openminion 0.1.25

Same probes, six weeks and 17 releases later: what changed between `openminion==0.1.8` (the 21 Oct run) and `openminion==0.1.25` (latest on PyPI)?

Environment: Windows 11, CPython 3.12.11, fresh `uv` venv with `openminion==0.1.25` (+ `tzdata` 2026.6, now a declared dependency). The 0.1.8 control uses the repo's original `openminion==0.1.8` venv with **the same MinionProbe code**, so a PASS on 0.1.25 is not an artefact of changed probes.

**Offline only.** No Gemini or Groq key was available for this run, so the model-backed columns of the 21 Oct matrix were not re-run. Their rows below say so.

## Headline

**All 5 offline failures of 21 Oct now PASS on 0.1.25 (6/6 offline probes, was 1/6).** The same probe code still reproduces all 5 on 0.1.8. `skill ingest` (#329) now keeps the declared `skill_id`, also checked offline. All of these were fixed by our merged PRs.

| Original failure (21 Oct, 0.1.8) | Issue → fix PR | 0.1.8 today (control) | 0.1.25 | Checked by |
|---|---|---|---|---|
| `diagnostics.home_isolation`: `identity.db` written to `~/.openminion` | [#323](https://github.com/openminion/openminion/issues/323) → [#335](https://github.com/openminion/openminion/pull/335) | FAIL | **PASS** | offline probe |
| `sessions.followup_not_replayed`: follow-up turn replays the first reply, 0 provider calls | [#324](https://github.com/openminion/openminion/issues/324) → [#334](https://github.com/openminion/openminion/pull/334) | FAIL | **PASS** | offline probe |
| `models.session_agent_binding`: explicit `agent_id` silently runs on the session owner's model | [#325](https://github.com/openminion/openminion/issues/325) → [#336](https://github.com/openminion/openminion/pull/336) | FAIL | **PASS**: rejected before any provider I/O with `TurnRequestError` naming both agents | offline probe |
| `diagnostics.rate_limit_after_tool`: 429 after a tool returned as text, `run_state=completed` | [#326](https://github.com/openminion/openminion/issues/326) → [#338](https://github.com/openminion/openminion/pull/338) | FAIL | **PASS**: `ProviderError(RATE_LIMITED)` | offline probe |
| `tasks.cron_schedules`: every `cron create --cron` fails on Windows (`unknown timezone: UTC`) | [#327](https://github.com/openminion/openminion/issues/327) → [#341](https://github.com/openminion/openminion/pull/341) | FAIL | **PASS** | offline probe |
| `skills.ingested_skill_applied`, first check: `skill ingest` stores every file as `skill` | [#329](https://github.com/openminion/openminion/issues/329) → [#339](https://github.com/openminion/openminion/pull/339) | `skill` | **`minionprobe.release_codename`** | offline CLI check ([`extra/`](extra/)); the live skill turn was not re-run |
| `tools.decorated_tool` on Gemini: closure judge replaces the grounded answer | [#328](https://github.com/openminion/openminion/issues/328) → [#337](https://github.com/openminion/openminion/pull/337), [#343](https://github.com/openminion/openminion/pull/343), [#351](https://github.com/openminion/openminion/pull/351) | n/a | **not re-run** (no Gemini key). On the fake provider the probe passes on both versions. The maintainer closed #328 after our live Gemini retest on 0.1.10 ([evidence](https://github.com/AliceMessi/minionprobe/tree/main/evidence/openminion-0.1.10-verification)). | — |
| `sessions.continuity_isolation` on Gemini / Groq-lean (`noted.` replay) | same root cause as #324 | n/a | **not re-run live**; the offline #324 probe passes | — |
| `diagnostics.run_stats`: `stats.llm_calls` 1 vs 2–12 calls on the wire | not filed | 0/10 turns match (fake provider) | 10/11 turns match (fake provider); only the handoff turn differs (stats 8, wire 10) | fake-provider smoke run ([`extra/`](extra/)) |
| `delegation.handoff` asks a risk confirmation | [#284](https://github.com/openminion/openminion/issues/284) (closed, not ours); now [#526](https://github.com/openminion/openminion/issues/526) (open, not ours) | asks (`Risk: financial`) | **still asks** (`Risk: write`, unknown reversibility) | fake-provider smoke run |
| `memory.cross_session_recall` (Gemini), `structured_output` (Groq-lean), Gemma 4 tool timeout | model behaviour, not filed | n/a | **not re-run** | — |

## SDK changes MinionProbe had to follow (0.1.8 → 0.1.25)

1. **A bare `@tool` now stops at a policy confirmation.** Since 0.1.11 a tool that declares no risk is a local write with unknown reversibility, so the default action policy asks before running it ([#464](https://github.com/openminion/openminion/issues/464); the README snippet doing the same was our [#745](https://github.com/openminion/openminion/issues/745), docs fixed in [#747](https://github.com/openminion/openminion/pull/747)). The probe and triage lookup tools are now declared `@tool(min_scope="READ_ONLY", idempotent=True)`. Without this, `tools.decorated_tool` and `diagnostics.rate_limit_after_tool` ended at "Policy confirmation required." and the tool never ran.
2. **#325 was fixed by rejecting the mismatch, not by switching agents.** `session_agent_binding` now passes when the explicit `agent_id` is either honoured or rejected before any provider I/O, and fails on any silent turn on the owner's model (as on 0.1.8).

No other probe broke on 0.1.25: the 10 model-scope probes run against the fake provider and none ends in `ERROR` (a crash inside MinionProbe) on either version (their model-behaviour checks are not meaningful on a scripted fake, so those verdicts are not reported as results).

## Files

| File | What it is |
|---|---|
| `run-055712-508cc5.{json,md}` | **0.1.25 offline run** (`python -m minionprobe run --providers local`): 6 PASS |
| `run-055050-307849.{json,md}` | 0.1.8 control, same probe code: 1 PASS / 5 FAIL |
| `extra/skill-ingest-329-0.1.25.json`, `extra/skill-ingest-329-0.1.8.json` | `skill ingest` of the probe `SKILL.md` (declared `skill_id` `minionprobe.release_codename`), via `extra/skill_cli_check.py` |
| `extra/fake-model-probes-0.1.25.json`, `extra/fake-model-probes-0.1.8.json` | the 10 model-scope probes against the scripted fake provider, via `extra/fake_model_probes.py` (smoke test: API compatibility and wire-level stats accounting) |

Tests: `python -m pytest -q` gives **23 passed** on 0.1.25. Four regression tests (#324, #325, #326, #329) pass on 0.1.25 and fail on 0.1.8.

Reproduce:

```bash
uv venv -p 3.12 .venv && uv pip install --python .venv/Scripts/python.exe -e ".[test]"   # pins openminion==0.1.25
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m minionprobe run --providers local
# control: the same probes on the original release
uv pip install --python .venv/Scripts/python.exe "openminion==0.1.8" && .venv/Scripts/python.exe -m minionprobe run --providers local
```
