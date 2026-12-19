# TriageMinion — OpenMinion 0.1 agent for office-operations request triage

Cortensor Hackathon #5 entry. An agent that takes an office inbox (purchase, facility,
contract, expense, report requests), classifies it, grounds each request in a local
registry, drafts the reply, and sends nothing until a person approves.

## Verified summary (3 lines)

1. **What it does & Cortensor integration** — TriageMinion runs on the OpenMinion 0.1
   Python SDK (`openminion==0.1.26`): six `@tool` declarations with real risk scopes
   (`READ_ONLY`, `idempotent`, `dangerous=True`), an `Agent(instructions, tools, session_id)`
   digest turn, and `agent.run(..., approval_callback=...)` as the gate in front of the
   irreversible `queue_reply` tool. It uses OpenMinion's bundled `cortensor` provider
   (Cortensor Portal path), so a Portal user only sets `CORTENSOR_API_KEY` and picks a
   model — nothing in the code changes.
2. **Verified reproducibility** — runs end-to-end with **16/16 passing automated tests**
   (`pytest -q`) and a deterministic offline path (`provider: echo`, no credential), so a
   judge can rerun the CLI, the audit trail and every decision without a live node or API key.
3. **Honest scope & setup** — every feature shown in the 72-second demo maps 1:1 to committed
   code in this repository, with no mocked UI screenshots or unimplemented endpoints. The
   demo replays captured CLI and `pytest` output (it is not a live screen capture), and the
   digest turn was run on the credential-free `echo` provider because no provider key was
   available; tool execution is proven by the deterministic path and the 16 tests, not by a
   model's tool call.

```
$ python -m triage_minion.cli
[triage_minion] session=triage-minion-1 inbox=data/inbox.jsonl tickets<= 10
[triage_minion] tickets=8 queued=6 needs_human=2 elapsed=2.17s
  T-1001 purchase  normal risk=low    owner=구매팀   queued=True
  T-1002 facility  high   risk=medium owner=시설팀   queued=True
  T-1003 contract  high   risk=high   owner=법무팀   queued=False
  T-1004 expense   high   risk=medium owner=재무팀   queued=True
  T-1005 report    normal risk=low    owner=운영기획  queued=True
  T-1006 facility  normal risk=low    owner=시설팀   queued=True
  T-1007 purchase  normal risk=low    owner=구매팀   queued=True
  T-1008 contract  normal risk=high   owner=법무팀   queued=False
```

## Why this workflow

Office-operations inboxes (총무/구매) are the least glamorous and most repeated agent
work in a manufacturing company: the same eight request types, the same missing fields,
the same "this one needs a signature". It is a good fit for an agent because the work is
bounded, the rules are written down, and the one dangerous step (sending a reply) is
easy to fence off.

The design puts the decision rules in plain Python (`triage_minion/policy.py`) and gives
the agent tools that call them. The model writes prose, never policy. That choice is
what makes the output auditable: a reviewer can rerun `pytest` and get the same
classification for the same ticket, with or without a model.

## Install and run

```bash
python3 -m pip install -e .            # installs openminion>=0.1.26
python3 -m triage_minion.cli           # creates .openminion/agents.json on first run
python3 -m pytest -q                   # 16 tests
```

No API key is needed for the run above: the first run writes a credential-free runtime
config (`provider: echo`), the same file `openminion config init --provider echo`
produces. To run the digest turn on a real model, set a provider in
`.openminion/agents.json` (`openai`, `anthropic`, `cortensor`, `ollama`, …) and put the
matching key in the environment (for the bundled Cortensor provider: `CORTENSOR_API_KEY`,
see `.env.example`), then rerun.

## What it exercises in the SDK

| Building block | Where |
|---|---|
| `@tool` with `min_scope` / `idempotent` / `dangerous` | `triage_minion/tools.py` |
| `Agent(instructions, tools, session_id)` + `agent.run()` | `triage_minion/pipeline.py` |
| `approval_callback` gate on the irreversible tool | `TriageMinion.approval_policy` |
| Session continuity and `resume=True` | tested in `tests/test_pipeline.py`, probed in `docs/BUILDING_BLOCKS_TESTED.md` |
| Tool result contracts / error strings | `read_ticket`, `lookup_registry` return typed error text instead of raising |
| Runtime config bootstrap | `triage_minion/bootstrap.py` |

Detailed findings — what worked and what did not — are in
[`docs/BUILDING_BLOCKS_TESTED.md`](docs/BUILDING_BLOCKS_TESTED.md), and the actionable
product feedback is in [`docs/WHAT_WE_LEARNED.md`](docs/WHAT_WE_LEARNED.md).

## Demo video

[`demo/triage_minion_demo.mp4`](demo/triage_minion_demo.mp4) — 72 seconds, 1280×720. It
shows the real CLI run (8 tickets → 6 queued, 2 held for a human, approval log, digest)
and the test suite (`16 passed`). It is rendered frame by frame from captured output
(`demo/cli_run.txt`, `demo/pytest_run.txt`) by `demo/make_demo_video.py`; it is a replay
of that real output, not a live screen capture.

## Layout

```
triage_minion/
  policy.py     classification, urgency, missing fields, risk, due date  (pure, tested)
  tools.py      6 OpenMinion tools, each with a declared risk scope
  pipeline.py   triage -> draft -> approval -> queue, plus the Agent digest turn
  store.py      JSONL inbox / drafts / outbox / journal
  bootstrap.py  writes .openminion/agents.json when missing
  cli.py        python -m triage_minion.cli
tests/          16 pytest cases (policy, store, tool declarations, end-to-end run)
data/           sample inbox + vendor registry
docs/           BUILDING_BLOCKS_TESTED.md, WHAT_WE_LEARNED.md
demo/           demo video, its source script and captured CLI/pytest output
out/            report.json from the sample run
```

## Output

`out/report.json` holds one record per ticket: category, urgency, score, amount parsed
from the text, missing fields, owner team, due date, risk, whether it was queued, and the
length of the draft. `data/journal.jsonl` is the append-only audit trail.

## Submission copy

`SUBMISSION.md` holds the DoraHacks "Submit Build" copy and the PR description.

## License

MIT.
