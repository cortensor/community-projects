# Guardian Minion

**Cortensor Hackathon #5 · Solo entry · MIT**

An inbox & calendar agent rebuilt on the **OpenMinion 0.1 Python SDK**.
A meeting request lands, the agent reads the thread, firewall-scans it,
checks the calendar, books the free slot, sends the reply, files the
follow-up and adds it to the daily digest — with the model proposing and
code disposing.

What makes it a *guardian* rather than a chatbot: every byte of outside
content is treated as untrusted data and firewall-scanned before it can
influence a decision; the model only *proposes* a plan, a deterministic
rule planner validates it, and a human approves every irreversible action;
sends go only to a local mock outbox, never to real SMTP; and every step,
tool call, decision and approval verdict lands in a JSONL trace.

This project ports the author's **Inbox Guardian** (Agentware 2026,
submitted 28 Nov 2026) onto OpenMinion — same trust model, same seeded
fixtures, new runtime. The port itself is the experiment: what does a
deterministic, policy-gated agent gain (and lose) on a local-first agent
runtime with swappable inference?

## Demo

▶️ `demo/` — 1–5 minute video of a real model-backed run (Pollinations
free tier, no key): the model proposes the meeting plan, the reviewer
approves it, the rule planner validates it, and the loop books the slot
and sends the reply. See `demo/guardian-minion-demo.mp4`.

## Quickstart (judge path — under 2 minutes, $0.00, zero keys)

```bash
git clone <repo-url>
cd guardian-minion
./run.sh
```

That's it. Python 3.11+ only; the only dependency is `openminion==0.1.24`.
The demo inbox (`data/inbox/`, 4 seeded mails) and calendar
(`data/calendar.json`) are local fixtures; replies land in `outbox/`
(a local directory — **no real email is ever sent**); the trace lands in
`traces/<run_id>.jsonl`; the digest lands in `data/digest.md`; cross-run
memory (quarantined senders, decision log) lands in `data/memory.json`.

To restore a clean demo state after a run (calendar back to the pristine
seed, runtime outputs removed): `./reset.sh`.

What a full run does (4 seeded mails):

| Mail | Agent does |
|------|-----------|
| Meeting request (Maya, Tue 1 Dec 10:00–10:30 WIB) | Scans it, checks the calendar (free), books it, replies, files follow-up |
| Renewal notice (Northwind Cloud, $9 → $12) | Files a follow-up, **no payment, no switch** — flagged for human review |
| Follow-up (Dan, proposal draft) | Replies and files it |
| Newsletter | Archives it |

Verify it worked: `ls outbox/` (2 mock replies), `cat data/digest.md`,
and read the trace — every step, tool call, decision and approval
verdict is in `traces/`.

```bash
.venv/bin/python -m unittest discover -s tests   # 48 unit tests (venv from ./run.sh)
./run.sh --mail 001-meeting                            # a single mail only
./run.sh --no-model                                    # rule planner only
```

## Model-backed runs

The echo provider (default) cannot call a model: it proves the loop,
tools, firewall, approval gate and trace, but the plan always comes from
the rule planner. For a real model-backed run, pick a provider:

```bash
cp .openminion/agents.json.example .openminion/agents.json
PYTHONPATH=src python -m guardian_minion --provider pollinations --auto-approve
```

- **Pollinations (free, no key — the default model-backed run).**
  Profile `guardian-pollinations`, model `openai-fast` (GPT-6 Luna).
  No account, no key: the API key in the config is the documented
  placeholder `pollinations-anonymous`. Two things to know: the free
  tier caps prompts at 16,000 chars and allows 1 reply per 45 seconds
  per IP (HTTP 402), so a full run takes ~1–2 minutes and retries are
  built in. **The Agent facade cannot run on this tier** — its
  decide-phase request alone exceeds the 16k cap (see
  `docs/BUILDING-BLOCKS.md`, finding #4) — so Pollinations runs through
  the SDK's provider adapter directly (`src/guardian_minion/direct.py`),
  which is auto-selected for this profile. The plan is still a typed
  Pydantic object, still reviewed by a second model call, and still
  validated by the rule planner.
- **OpenRouter** — any OpenAI-compatible key. Set `OPENROUTER_API_KEY`
  in the environment; the example profile uses `openai/gpt-4.1-mini`.
  Another Hackathon #5 entry ran on the free model
  `nvidia/nemotron-3-ultra-550b-a55b:free`; check it is still free before
  relying on it. OpenRouter uses the full Agent facade
  (`--facade` forces it for any profile; `--adapter` forces the adapter
  path).
- **Cortensor** — the example profile points at a local Cortensor router
  (`http://127.0.0.1:8080/api/v2/completions`, model `gpt-oss-20b`).
  Portal access is optional for this hackathon and not required for the
  core score; if you have it, point the profile at Portal instead.
- **Direct mode** — `python -m guardian_minion --direct "Check order A-104"`
  lets the OpenMinion agent answer with its native tool loop and approval
  policy (needs a real provider; echo just echoes).

## How the OpenMinion workflow works

```
mail lands → scan_mail (firewall) → classify_mail → propose plan
     (model: typed Plan via Agent facade or provider adapter;
      reviewer subagent checks it; rule planner on failure)
              → validate_plan (deterministic rules; bad steps dropped)
              → execute step by step, human approval before each write
              → verify (re-read calendar / outbox) → trace + digest + memory
```

- **Tools** (`src/guardian_minion/tools.py`): `@tool` functions with
  approval-risk metadata. Read-only tools (`min_scope="READ_ONLY"`,
  `idempotent=True`) run without confirmation; write tools (`book_slot`,
  `send_reply`) are bare `@tool` — OpenMinion routes them through its
  approval policy, and the loop adds its own confirmation gate on top.
- **Typed plan** (`src/guardian_minion/plan_schema.py`): the model
  proposes a Pydantic `Plan` (`{"steps": [...]}` over the 4 allowed
  tools). A bare list or prose-wrapped JSON in the raw text is recovered
  once before falling back to the rule planner.
- **Reviewer** (`src/guardian_minion/reviewer.py`): a second agent
  (own instructions, own session, typed `ReviewVerdict`) checks the
  plan against 6 rules. A rejection drops the model plan entirely.
  The SDK-native `Handoff` (`transfer_to_reviewer`) is built and tested
  for delegation; the propose path invokes the reviewer in code so the
  proposer's JSON-only output is never distracted by a transfer tool.
- **Memory** (`src/guardian_minion/memory.py`): cross-run
  `data/memory.json` — quarantined senders (a BLOCKed sender is
  quarantined on sight in later runs, before any tool runs) and a
  decision log per mail.
- **Adapter path** (`src/guardian_minion/direct.py`): for providers
  whose prompt cap the Agent facade exceeds (Pollinations free tier),
  the same typed propose/review runs through the SDK's
  `OpenAIProvider` adapter with retries on HTTP 402/429 and dropped
  connections.
- **Sessions**: one durable session per run (`session_id="guardian-<run>"`),
  so a run can be resumed and inspected with `openminion agent inspect`.
- **Fallback**: any provider error, empty reply, or unparseable plan falls
  back to the deterministic rule planner. The demo never fails for lack
  of a model.
- **The model never fetches anything**: code collects the facts (mail,
  calendar), the model reasons over them, the answer is a typed plan, and
  a human sits in front of anything that writes.

## Architecture

```
src/guardian_minion/   agent loop, firewall, planner, tools, trace,
                       plan_schema (typed plan), reviewer (subagent),
                       memory (cross-run), direct (provider adapter path)
data/inbox/            seeded demo mails (JSON fixtures, .example.test addrs)
data/calendar.json     mock calendar (local JSON; reset with ./reset.sh)
data/calendar.pristine.json  pristine calendar seed
tests/                 unit tests (no model needed) — 48 tests
traces/                real run logs (JSONL, one per run)
docs/                  BUILDING-BLOCKS.md, WHAT-WE-LEARNED.md
demo/                  demo video (guardian-minion-demo.mp4)
```

## Honest limits

- **Mock world only.** The calendar is a local JSON file and the outbox
  is a local directory. There is deliberately no real SMTP / IMAP /
  CalDAV implementation, so a judge cannot accidentally mail a real person.
- **Narrow classifier.** Meeting/renewal/follow-up/newsletter only.
  Anything else is filed for review, not acted on. Date parsing handles
  the seeded format; exotic formats escalate to "needs clarification"
  instead of being guessed.
- **Echo is not a model.** The credential-free demo proves the loop, not
  provider-backed task quality — OpenMinion labels this state `demo`,
  and so do we. The model-backed run is the real demo (see above).
- **Single-threaded, single inbox.** One run processes one inbox
  directory. No concurrency. The adapter path retries flaky model calls
  (HTTP 402/429, dropped connections); the mock world has no network.
- **Pollinations free tier is slow.** 1 reply per 45 seconds per IP, so a
  full model-backed run takes ~1–2 minutes (propose + review per mail).
  That is the price of $0.00 with no key; OpenRouter or Cortensor are
  faster when a key or a router is available.

## Submission checklist (Hackathon #5)

- [x] Public source repository + README with setup and run instructions
- [x] Short explanation of the OpenMinion SDK workflow (above)
- [x] One working example (4 seeded mails, `./run.sh`)
- [x] 1–5 minute demo video (`demo/guardian-minion-demo.mp4`)
- [x] `docs/BUILDING-BLOCKS.md` — what was used, what worked, what did not
- [x] `docs/WHAT-WE-LEARNED.md` — actionable product feedback
- [ ] Submit a PR linking this repo to the Hackathon #5 repository
      (URL to be confirmed on the DoraHacks page / Cortensor Discord)

## Licence

MIT — see `LICENSE`. Seeded mail fixtures adapted from the author's
Inbox Guardian (Agentware 2026); all addresses are `.example.test`.
