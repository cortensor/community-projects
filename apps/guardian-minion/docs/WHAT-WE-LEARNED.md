# What We Learned

Notes from building Guardian Minion on OpenMinion 0.1.24 (full build,
28 Nov 2026). The skeleton-phase notes are kept below; the model-backed
findings are new.

## Model-backed findings (full build)

### 1. The model proposes good plans — but only when told to propose the complete handling
The first model-backed run produced a valid plan that was only
`[check_calendar]`: the model checked the slot and stopped. The
instructions said "propose a short plan" without saying the plan should
cover the whole handling. Adding one sentence — "propose the COMPLETE
handling: check_calendar first, then book_slot, then draft_reply
(confirm), then send_reply (confirm)" — produced the full 4-step plan
on the next run, which the reviewer approved and the validator accepted
unchanged (`dropped: []`). Lesson: a small model on a free tier follows
the letter of the instructions; the "obvious" next steps are not
obvious to it. State the whole shape.

### 2. The reviewer subagent works — including when it is wrong
In one run the reviewer rejected a correct plan, arguing the
check_calendar and book_slot steps "do not specify the same slot
unambiguously: the mail gives the time zone as WIB, but the steps omit
it." The timestamps were identical and in the calendar's Asia/Jakarta
timezone; the missing suffix is normal. The loop did the right thing —
dropped the model plan and used the rule planner — but the rejection was
a false positive. Fix: the reviewer instructions now define "same slot"
explicitly (identical start/end timestamps; a missing timezone suffix
is normal, not a mismatch). The next run approved the same plan.
Lesson: a reviewer needs the same precision as the proposer, and a
false-positive rejection is cheap (rule-planner fallback) while a
false-negative approval would not be — the asymmetry is the point of
having both the reviewer AND the deterministic validator.

### 3. The free tier is flaky; the loop must be boring about it
Pollinations anonymous: prompts capped at 16,000 chars (finding #3),
1 reply per 45 seconds per IP (HTTP 402, finding #5), occasional
dropped connections, and one transient "shared-key budget exhausted"
message that cleared on retry. Every one of these is survivable because
the loop treats a model failure as "use the rule planner", never as a
crash. A propose + review cycle takes ~1–2 minutes on the free tier;
the demo is slow, never wrong. If you run the demo twice in a row, the
second run's first call will 402 and retry — that is expected, not a
bug.

### 4. The Agent facade is too heavy for the free tier (finding #4)
This is the build's biggest finding and it is not about our agent at
all: `Agent.run()` issues a decide-phase request carrying ~17k chars of
task-context instructions plus ~26k chars of built-in coding tools,
which alone exceeds Pollinations' 16k cap. The fix — calling the SDK's
own provider adapter directly — is documented in
`src/guardian_minion/direct.py` and `docs/BUILDING-BLOCKS.md`. The
typed plan, the reviewer, and the rule-planner validation are all
unchanged; only the HTTP-issuing layer differs. For a hackathon judge
on a free tier, "the facade works" and "the demo works" are two
different claims, and the second one is what matters.

### 5. Typed output does not remove the parse fallback — it changes what it is for
With `output_type=Plan`, a well-formed reply validates cleanly and
`.output` is a real Pydantic object. But the model still sometimes
returns a bare `[...]` list instead of `{"steps": [...]}` (or prose
around the JSON), which raises `AgentOutputValidationError`. The
recovery — parse the raw text once, accept either shape — is still
needed, and it is the same code on both the facade and the adapter
path. Typed output buys machine-checkable structure, not freedom from
recovery code.

### 6. Cross-run memory is a one-file feature with an outsized payoff
`data/memory.json` (quarantined senders + a decision log) is ~60 lines
of code, but it is the difference between "the agent quarantines a
spammer every time it sees them" and "it quarantines them once and
remembers". The test proves the second mail from a quarantined sender
is stopped before the firewall even runs. For a guardian agent, memory
is a safety feature, not a convenience.

## Skeleton phase (kept)

### What worked
1. **The trust split fits the SDK.** OpenMinion's read-only vs write
   tool metadata (`min_scope="READ_ONLY"` vs bare `@tool`) maps exactly
   onto the pattern that made Inbox Guardian trustworthy: code collects
   facts, the model reasons, a human sits in front of anything that
   writes. The SDK did not fight this design at any point.
2. **Credential-free onboarding is real.** `openminion config init
   --provider echo` + `openminion run "hello"` worked on the first try
   with no key, no account, no network model call. That is the right
   default for a hackathon: a judge can reproduce the loop in 2 minutes.
3. **Tools stay plain Python.** A decorated `@tool` function is still
   directly callable and unit-testable without a model. 48 unit tests
   in this repo run with no provider at all, which is how the
   deterministic core (firewall, calendar, planner) stays honest.
4. **Swappable inference is not a slogan here.** The same agent code
   runs against echo, OpenRouter, or a local Cortensor router by changing
   one agent profile in `agents.json`.

### What broke / rough edges
1. **A misspelled provider name fails late.** A typo in `agents.json`
   (e.g. `openroutre`) is not validated at config load; the first
   `Agent.run()` fails instead. Actionable: validate provider names
   against the known catalog at `config init` / first `Agent()` build
   and print the valid list.
2. **Cortensor provider's default is a silent trap.** It points at a
   local router on `127.0.0.1:8080`. With no router running, the error
   is a bare connection failure, not "no Cortensor router found — start
   one, or use Portal". Actionable: catch the connection error and
   explain the two paths (local router vs Portal) in the message.
3. **Echo is honest but thin.** Demo mode labels itself `demo`, which
   is good — but a first-time builder can mistake an echo run for a
   model run because the output looks like a normal reply. Actionable:
   prefix echo replies or print a one-line banner in `run()` when the
   provider is echo.
4. **Config is big for what a small agent needs.** The generated
   `agents.json` is ~400 lines; our hand-written config is ~30 lines
   and works. Actionable: ship a documented minimal config in the
   quickstart (we did, in `.openminion/agents.json.example`).

## What we would change in OpenMinion (feedback for the team)
- Eager provider-name validation with a helpful error (see 1).
- A friendlier Cortensor-provider error naming the two setup paths (see 2).
- A visible `demo` banner on echo runs (see 3).
- A minimal `agents.json` template in the official quickstart (see 4).
- **NEW:** a lean mode for `Agent` that skips the task-context system
  prompt and the built-in coding toolset when the agent has no tools
  and no handoffs (finding #4) — or at least a documented prompt-size
  budget so builders on capped providers know the facade's fixed cost.
- **NEW:** defensive `no_proxy` parsing in the httpx client, with a
  fallback to `urllib` (finding #2).
- **NEW:** built-in retry with backoff on HTTP 402/429 from providers
  (finding #5).

## Answered from the skeleton's "still to learn"
- Real model-backed plan proposals: the model proposes a validator-clean
  plan on the first try once the instructions state the complete
  handling (finding #1). Before that fix, it proposed a valid but
  minimal plan.
- Typed output: it gives machine-checkable structure, but the raw-text
  recovery is still needed (finding #5 above).
- Delegation: the reviewer caught a (false-positive) issue the validator
  would have accepted — it adds a second, independent check with a
  different failure mode, which is the point. It is not redundant with
  the validator; it is complementary.
- Cortensor Portal: still untested — no access granted during the build
  (see README). The Cortensor profile is configured and documented for
  a judge who has Portal access.
