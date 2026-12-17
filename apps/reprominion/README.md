# ReproMinion

**Turn a GitHub bug report into a runnable, failing reproduction — with an
OpenMinion agent doing the reading, drafting and verification, and deterministic
code deciding the verdict.**

Built for **Cortensor Hackathon #5** (DoraHacks 2418) on `openminion==0.1.27`.

Most submitted agents triage, summarize or audit issues. ReproMinion closes the
loop the maintainers actually care about: it produces `repro.py` that **fails
on purpose** on the pinned package version, re-runs it to prove determinism,
and leaves the evidence on disk.

## The problem

A good bug report still leaves work: someone has to turn prose and a snippet
into the smallest script that fails, run it against the exact released version
in a clean environment, and decide whether the failure is the reported bug or a
broken script. That work is repetitive and easy to get subtly wrong.

## What it does

```
GitHub issue
   │
   ▼
[1] Intake agent ── fetch_github_issue (READ_ONLY @tool, forced_tools)
   │                 writes issue.json, streams progress to run.log
   ▼
[2] Memory recall ── memory.search (native tool) for a prior repro recipe
   ▼
[3] Planner agent ── output_type=ReproPlan (Pydantic structured output)
   │                 tools=[], issue-scoped session_id reused across attempts
   ▼
[4] Sandbox ── static script guard + cached per-version venv
   │           (openminion==0.1.27) + run repro.py (timeout, scrubbed env)
   ▼
[5] Verdict ── deterministic criteria → REPRODUCED / NOT_REPRODUCED / INCONCLUSIVE
   │           if REPRODUCED: bounded subagent verifier re-runs script → determinism
   │           if not REPRODUCED: retry with the actual run log in the prompt (≤ N)
   ▼
[6] Artifacts ── out/<issue>/{repro.py, REPORT.md, verdict.json, run.log}
   │
   └─ optional approval-gated publish_comment (dangerous @tool; dry-run by default)
```

### Verdict rules (`reprominion/verdict.py`, pure and unit-tested)

- **REPRODUCED** — every criterion in the model's `ReproPlan` matched a completed
  run (default: the script exits non-zero, i.e. its assertion of *expected*
  behaviour failed), and the determinism re-run matches too.
- **NOT_REPRODUCED** — the script ran but the criteria did not match.
- **INCONCLUSIVE** — sandbox install failed, the static guard rejected the
  script, it timed out, it failed with a script-defect error
  (`SyntaxError`/`NameError`/`ImportError`/`ModuleNotFoundError`), the planner
  produced no valid `ReproPlan`, or the second run disagreed with the first.

The model never decides the verdict. It drafts the *claim* (`ReproPlan.script`,
`criteria`, `expectation`); the sandbox and `evaluate()` decide.

## Quickstart

Requires Python 3.11+ and a working `openminion==0.1.27`.

```bash
git clone https://github.com/gopanihitansh5-collab/reprominion
cd reprominion
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export OPENMINION_HOME="$PWD/.om-home"          # project-local runtime state (gitignored)

# Configure a provider (any OpenAI-compatible endpoint). No secret is written to disk:
export OPENAI_COMPATIBLE_BASE_URL="https://api.tokenrouter.com/v1"
export OPENAI_COMPATIBLE_MODEL="deepseek/deepseek-v4.1-flash-1214-free"
export OPENAI_COMPATIBLE_API_KEY="..."          # or source your own env file
# Optional second profile used when the primary raises ProviderError:
export FALLBACK_BASE_URL="https://api.tokenrouter.com/v1"
export FALLBACK_MODEL="deepseek/deepseek-v4.1-flash-1017-free"
export FALLBACK_API_KEY_ENV="OPENAI_COMPATIBLE_API_KEY"
bash scripts/setup_provider.sh
```

Reproduce one issue:

```bash
python -m reprominion reproduce https://github.com/openminion/openminion/issues/1219 \
  --version 0.1.27 --max-attempts 2 --json
```

Run the pinned real-issue demo (doctor → skill → skill scout → issues → approval-gated publish demo):

```bash
make demo
# or:
python -m reprominion demo --issues 1219,1233 --max-attempts 2
```

Offline, no model, no network (unit tests + a fake-plan end-to-end CLI run):

```bash
make test            # pytest, 80+ tests, integration test skipped unless REPROMINION_REAL_MODEL=1
```

## Artifacts

```
out/<issue>/
  repro.py          the minimal failing reproduction (the best/last plan)
  REPORT.md         verdict, plan, criteria table, stdout/stderr, attempts, SDK evidence
  verdict.json      machine-readable VerdictReport (verdict, criteria, exit code, determinism, model, timing)
  run.log           timestamped workflow log incl. PhaseStatus progress events
  run2.log          determinism re-run output (when REPRODUCED)
  issue.json        issue as fetched through the read-only GitHub tool
  attempts/attempt-N.json   raw plan, raw model text on validation failure, guard violations, run tails
  attempt-N.run.log
  approval_*.jsonl  approval callback decisions
  comment.draft.md  dry-run publish draft (only if the publish gate was exercised)
demo/
  RUN_MANIFEST.json model/provider/SDK version, per-issue verdicts, latency, model calls, doctor summary
  <issue>/...       copies of the artifacts above
  doctor.json       raw `openminion doctor --check-turn --json`
  skill_scout.json  the skill.get turn loading the stored issue-reproduction skill
```

## How OpenMinion is used (not checkboxes)

| Building block | In ReproMinion |
|---|---|
| `Agent` | six phases: intake, skill scout, memory recall/save, planner, verifier, publish |
| `@tool` + scopes | `fetch_github_issue` (`READ_ONLY`, idempotent), `run_repro_script` (`WRITE_SAFE`), `publish_comment` (`dangerous=True`) |
| `forced_tools` | intake, memory tools, verifier tool, publish tool |
| Structured output | `Agent(output_type=ReproPlan, tools=[])`; `ReproPlan`/`Criterion` Pydantic models |
| Sessions | issue-scoped `session_id`; same planner Agent + session across retry attempts; separate ids for fallback / memory / publish |
| Memory | native `memory.search` recall before planning; `memory.write` saves a `fact:repro-<repo>-<issue>` recipe with an approval callback |
| Skills | `.agents/skills/issue-reproduction/SKILL.md`, installed with `openminion skill ingest` + `admit`, loaded at runtime with the `skill.get` tool (`demo/skill_scout.json`) |
| Delegation | bounded `subagent()` determinism verifier that re-runs the script through an approval-gated tool; parent compares outputs deterministically |
| Approval callback | deny-by-default `ApprovalGate` with JSONL audit trail; scoped allows for `memory.write` / `run_repro_script`; dangerous `publish_comment` demonstrated with deny **and** allow (dry-run, never posts) |
| Streaming / progress | `run_stream(..., on_delta=...)`; PhaseStatus events logged to `run.log` |
| `ProviderError` handling | rate-limit detection + backoff, fallback `agent_id="fallback"` profile on its own session, graceful degradation of intake/memory |
| Diagnostics | `openminion doctor --check-turn --json` saved in `demo/doctor.json` |

`publish_comment` never posts in a demo: unless `REPROMINION_ALLOW_POST=1` and
`GITHUB_TOKEN` are both set, an allowed call only writes `comment.draft.md` and
returns `DRY_RUN`.

## Real-model evidence

> Filled from the recorded run: see `demo/RUN_MANIFEST.json`, `demo/<issue>/verdict.json`
> and `demo/<issue>/REPORT.md` for the machine-readable facts.

### Issue #1219 — **REPRODUCED** (real model, 2026-12-17)

| | |
|---|---|
| Issue | `openminion/openminion#1219` — *[0.1.26] A text reply holding only the `respond` arguments reaches the user as raw JSON* |
| Pin / environment | `openminion==0.1.27` in a cached venv (Python 3.14.9), offline, 60 s timeout |
| Model | TokenRouter `deepseek/deepseek-v4.1-flash-1214-free` (fallback `deepseek-v4.1-flash-1017-free`), SDK `0.1.27` |
| Plan | one real planner turn (199.9 s) on an issue-scoped session; the reply used the model's own schema (`objective`, `package: {name, version}`, `expected_assertion`, …) and the tolerant `recover_plan_from_text()` mapped it to `ReproPlan`. Raw assistant message kept in `demo/1219/model_raw_attempt-1.json` (session `turns.rowid=59`, `turn_id=8cda76e2904c491cba5e5a01340ef2f0`) |
| Script | 50 lines, imports only `openminion.modules.llm.providers.tool_calling`; asserts that a bare `respond`-arguments JSON is either extracted as a `respond` call or flagged as a raw tool payload |
| Sandbox evidence | `exit_code=1`, duration `7.499 s`, SHA-256 `7a886bc5…`; final assertion fails with `calls=[]` and `leak_detected=False` — exactly the issue's observed output on 0.1.27 |
| Verdict | **REPRODUCED** — criterion `exit_nonzero` passed; determinism re-run exit code 1, identical `true` (`demo/1219/run2.log`) |
| Publish approval gate | deny: `tool_calls=0`, `Confirmation denied. The action was not run.` (51.2 s); allow: `tool_calls=1`, dry-run draft in `demo/1219/comment.draft.md`, `posted=false` (75.5 s) |
| Skill | `issue-reproduction` admitted & read back as `verified` (`demo/skill_install.json`); `skill.get` scout implemented in `demo.py` |
| Evidence | `demo/RUN_MANIFEST.json`, `demo/1219/{REPRODUCED in REPORT.md, repro.py, verdict.json, run.log, run2.log, attempt-1.run.log, attempts/, model_plan.json, model_raw_attempt-1.json, publish_gate_deny.json, publish_gate_allow.json, comment.draft.md}` |

**What this does and does not prove.** The failing script and the plan came from
the real model; the sandbox, criterion evaluation and determinism check were
executed for real on `openminion==0.1.27`. The plan needed the tolerant schema
recovery described in `WHAT_WE_LEARNED.md` §2. A second real intake turn on the
same model fetched `demo/1219/issue.json` through the READ_ONLY
`fetch_github_issue` tool (`tool_calls=1`, 47.9 s), and the memory roundtrip
(save + search) was verified in a real probe (26 s / 48 s). The full
`python -m reprominion demo` one-shot run was **not** captured end-to-end in
this session: free-provider turns take minutes each, `doctor --check-turn`
timed out at 80 s on the free TokenRouter model, and only issue #1219 was run
(model #1214 was left out for time). Those gaps are reported rather than hidden;
the demo command and all blocks are implemented and exercised individually.


## Tests

- `tests/test_models.py` — `ReproPlan`/`Criterion` validation, tolerant key mapping.
- `tests/test_issue.py` — URL/number parsing, REST fetch via fake transport, cache roundtrip.
- `tests/test_verdict.py` — full verdict matrix: criteria, timeout, guard, install failure, script defects.
- `tests/test_sandbox.py` — static guard, secret scrubbing, real subprocess run/timeout, env naming.
- `tests/test_workflow_fake.py` — full workflow with an injected fake planner: REPRODUCED, retry with logs, exhausted attempts, guard failure, install failure, pin override, planning failure retry, deterministic re-run, non-deterministic downgrade.
- `tests/test_approvals.py` — approval gate deny/allow/scoping/audit log.
- `tests/test_cli.py` — parser, `--help`, offline end-to-end `reproduce --fake-plan`.
- `tests/test_integration_real.py` — live model on issue #1219, skipped unless `REPROMINION_REAL_MODEL=1`.

`pytest -q` → **85 passed, 1 skipped** (the gated integration test).

CI: `.github/workflows/ci.yml` (ubuntu-latest, Python 3.12) installs runtime deps
and runs the offline test suite; a second job installs the package and smoke-tests
`python -m reprominion --help`.

## Honest limits

- **Isolation-lite.** The sandbox is a per-version venv, a fresh working
  directory, a scrubbed environment (`*TOKEN*`, `*KEY*`, `*SECRET*`, … removed)
  and a timeout. The static script guard (no network/subprocess/eval/absolute
  paths/trivial `assert False`) is a review aid, **not a security boundary**.
  Do not point it at untrusted issues without an OS-level sandbox.
- **The script is model-authored.** A wrong-but-failing script can satisfy
  `exit_nonzero`. ReproMinion mitigates this with explicit expected-behaviour
  instructions, a guard against trivial always-fail assertions, the printed
  script in `REPORT.md`, stdout/stderr evidence, and a determinism re-run — but
  a human should read `repro.py` for high-stakes claims. The verdict is
  reproducible evidence, not proof of root cause.
- **Model latency.** A single structured turn on a free provider can take
  30 s–several minutes because one SDK turn performs several internal LLM calls.
  Long planner prompts need generous `--turn-timeout`; the CLI defaults to 240 s.
- **Retries cost time.** `--max-attempts` defaults to 3; the demo uses 2.
  Each attempt is a full plan → run → verdict cycle.
- **No comment posting.** The publish tool is approval-gated and dry-run by
  default; no demo in this repository posts to GitHub.
- **Issue scope.** GitHub REST fetch is read-only and public; private-repo
  issues need `GITHUB_TOKEN` in the environment.

## Repository layout

```
reprominion/
  agents.py      instructions + @tool factories (fetch, run_repro_script, publish_comment)
  approvals.py   ApprovalGate (deny-by-default, JSONL audit)
  cli.py         reproduce | demo | publish | install-skill | doctor
  demo.py        one-command demo orchestration + manifest
  github_issue.py issue ref parsing, REST fetch, cache, prompt block
  models.py      ReproPlan, Criterion, VerdictReport, RunResult, DeterminismCheck
  report.py      repro.py / verdict.json / REPORT.md writers
  runtime_info.py provider/model introspection without secrets
  sandbox.py     cached venv, static guard, scrubbed env, timed run
  skills.py      ingest/admit/read-back of the bundled skill
  verdict.py     deterministic verdict evaluation
  workflow.py    intake → memory → plan/retry loop → sandbox → verifier → report
.agents/skills/issue-reproduction/SKILL.md   the reproduction skill
scripts/setup_provider.sh                    reproducible provider setup
tests/                                       pytest suite (offline + gated integration)
demo/                                        recorded real-model evidence + manifest
```

## License

MIT — see [LICENSE](LICENSE).
