# Cortensor Hackathon #5 — submission copy

Submit at https://dorahacks.io/hackathon/2418 (deadline 2026-12-19 16:59 KST).
The hackathon asks for a PR to its dedicated repository; the fields below are what goes
into the DoraHacks "Submit Build" form and the PR description.

## Project name

TriageMinion — an office-ops triage agent with a working approval gate

## Verified summary (README, 3 lines)

1. **What it does & Cortensor integration** — TriageMinion runs on the OpenMinion 0.1 Python SDK (`openminion==0.1.26`): six `@tool` declarations with real risk scopes (`READ_ONLY`, `idempotent`, `dangerous=True`), an `Agent(instructions, tools, session_id)` digest turn, and `agent.run(..., approval_callback=...)` as the gate in front of the irreversible `queue_reply` tool. It uses OpenMinion's bundled `cortensor` provider (Cortensor Portal path), so a Portal user only sets `CORTENSOR_API_KEY` and picks a model — nothing in the code changes.
2. **Verified reproducibility** — runs end-to-end with **16/16 passing automated tests** (`pytest -q`) and a deterministic offline path (`provider: echo`, no credential), so a judge can rerun the CLI, the audit trail and every decision without a live node or API key.
3. **Honest scope & setup** — every feature shown in the 72-second demo maps 1:1 to committed code in this repository, with no mocked UI screenshots or unimplemented endpoints. The demo replays captured CLI and `pytest` output (not a live screen capture), and the digest turn was run on the credential-free `echo` provider because no provider key was available; tool execution is proven by the deterministic path and the 16 tests, not by a model's tool call.

## Links

- Public repository: https://github.com/antjs2109-make/cortensor-triage-minion
- Hackathon PR (cortensor/community-projects, `apps/triage-minion/`): see the PR link
- Demo video: https://github.com/antjs2109-make/cortensor-triage-minion/blob/main/demo/triage_minion_demo.mp4

## One line

An OpenMinion 0.1 agent that classifies an office inbox, grounds each request in a local
registry, drafts the reply, and refuses to send anything a person has not approved.

## What it does

Eight request types (purchase, facility, contract, expense, report, other) come in as
JSONL. For each one the agent: lists and reads the ticket, runs the deterministic policy,
looks the vendor or item up in a local registry, saves a draft, and queues a reply only
if the request is below the approval threshold. Contract requests and purchases over
3,000,000 KRW are always held for a person. `out/report.json` carries the decision for
every ticket and `data/journal.jsonl` is the audit trail.

## OpenMinion SDK usage

- Six `@tool` declarations with real risk scopes: four `READ_ONLY`, one local write
  (`idempotent=True`), one `dangerous=True` (`queue_reply`).
- `Agent(instructions, tools, session_id)` for the digest turn, with the same tool set the
  pipeline uses.
- `agent.run(..., approval_callback=...)` as the gate; the callback approves low risk and
  refuses high risk, and prints each decision into the run log.
- Runtime bootstrap through the config API (`OpenMinionConfig`, `save_config`) so the
  project runs on a machine with no provider key.
- Session continuity (`session_id`, `resume=True`) and `AgentRunResult.stats` for the run
  report.

## How to run

```bash
python3 -m pip install -e .
python3 -m triage_minion.cli        # 8 tickets, 6 queued, 2 held for a human
python3 -m pytest -q                # 16 passed
```

## Building Blocks Tested / What We Learned

`docs/BUILDING_BLOCKS_TESTED.md` and `docs/WHAT_WE_LEARNED.md`. Six findings, all
reproducible on 0.1.26 with the echo provider. The two that matter most:

1. `forced_tools` is silently skipped on the echo provider and the turn still reports
   `completed` (`tool_calls: 0`) — a harness cannot tell "gated" from "never called".
2. The action policy cannot be exercised without a model provider, so an approval gate is
   not CI-testable offline. A `dry_run=True` on `agent.run` would fix it.

## Honest scope notes

- The demo runs on the credential-free `echo` provider, because we have no Portal or
  provider key. The digest turn therefore returns the prompt unchanged; tool execution is
  proven by the deterministic path and by 16 tests, not by a model.
- No wallet, no token, no payment step: the agent writes local files only.
- Language is Korean for the ticket data, English for code and docs.

## Demo video

`demo/triage_minion_demo.mp4` — a terminal replay of the real run and the test suite
(2 minutes). It plays back captured output, not a live screen capture, and the README says
so.
