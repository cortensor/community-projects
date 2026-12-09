# Rubric mapping

The event asks for: meaningful use of the OpenMinion 0.1 Python SDK, one repeatable workflow, a
real model-backed run, and a report of which building blocks were tested plus the bugs and rough
edges found `[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
The rules state that a simple, reliable agent is competitive
`[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.

| Requirement | How it is met | Evidence |
|-------------|---------------|----------|
| Meaningful SDK use | `Agent`, `@tool` with a read-only scope, `output_type`, `forced_tools`, `subagent`, `session_id`, `run_state`, `stats` and the SDK error classes are all used in product code | `src/openminion_triage/agent.py`, `src/openminion_triage/tools.py`, `src/openminion_triage/probes.py` |
| One repeatable workflow | One command, `openminion-triage run --issue ISS-101`, reads the record, classifies it, decides the next action, returns a validated decision and writes a run receipt | `src/openminion_triage/cli.py`, `reports/runs/` |
| A real model-backed run | The whole corpus ran live against `gpt-6.2-sol`: five issues, five completed runs, five validated decisions, one `read_issue` call through the SDK registry per run, plus a successful `openminion doctor --check-turn` | `reports/runs/`, `reports/diagnostics-live.json` |
| Building blocks tested | 18 probes with per-probe status and detail, a test that pins every offline status and a test that pins every live status | `reports/diagnostics-echo.json`, `reports/diagnostics-live.json`, `tests/test_probes.py`, `tests/test_live_report.py` |
| Bugs and rough edges | Fourteen rough edges recorded, each with a reproduction, most of them confirmed by an executed failure rather than by reading code | `AUDIT.md`, `docs/BUILDING-BLOCKS.md`, the rough edges section of both reports |
| Reliability | 78 offline tests, ruff and strict mypy clean, no network needed for the test suite | `uv run pytest -q`, `uv run ruff check .`, `uv run mypy src` |
| Submission package | A demo script, a building blocks note, a what we learned note with actionable product feedback, and a README that matches the checklist | `docs/DEMO.md`, `docs/BUILDING-BLOCKS.md`, `docs/WHAT-WE-LEARNED.md`, `README.md` |

## Deliberate choices

- One workflow, not a product. The rules reward a reliable, repeatable agent over breadth.
- The failure is the deliverable. The structured-output probe fails on purpose in the offline
  mode, and the report says so instead of hiding it.
- The probe list is the claim list. A building block that is not probed cannot be claimed, and
  a probe that is not in `tests/test_probes.py` or `tests/test_live_report.py` fails the test
  suite.
- Every claim in a decision is linked back to the tool call that produced the fact, so the
  workflow is explainable without reading the prompt.
- The bridge is a transport, not a second agent. It exists because no SDK adapter speaks the
  Responses API, and it is documented as a rough edge rather than hidden.
- No frontend, no multi-agent orchestration, no memory service. Each of those would be a way to
  avoid finishing the workflow.
