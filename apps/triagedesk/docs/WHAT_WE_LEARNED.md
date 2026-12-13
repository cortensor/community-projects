# What We Learned

Actionable feedback from building TriageDesk on OpenMinion 0.1.25
(see [BUILDING_BLOCKS.md](BUILDING_BLOCKS.md) for the evidence table, and
`demo-notes/` for the full run logs — including the failed attempts).

## What worked well

- **The permission model is the standout feature.** Declaring intent on the
  tool (`min_scope="READ_ONLY"` vs. a plain write tool) and letting the
  action policy + approval callback enforce it made "the agent can read
  anything but must ask before it writes" a five-line host concern instead
  of a framework fight. In the completed run, all 5 writes passed through
  the callback and every read ran free. This is the pattern agent apps
  actually need.
- **Local-first is real — and tougher than we expected.** Config, sessions,
  and state all live in one inspectable directory. Our demo session spanned
  four separate processes (three triage turns + recall runs) and survived
  two sandbox VM replacements in between, resuming from disk each time
  with no daemon babysitting. One sharp caveat, though: the *state*
  survived, but the model's *recall* of that state did not (item 10 in
  BUILDING_BLOCKS.md) — see the product thought below. For a triage tool
  that runs on a maintainer's laptop, the local-first storage is exactly
  right; just don't mistake it for a memory the model can narrate.
- **Continuation by design.** When a turn hit its time budget, the runtime
  said so plainly — *"Continue in a new turn to resume"* — and resuming
  actually worked, because the session is durable and our `list_issues`
  is ledger-aware. Long batch jobs on slow hardware are a legitimate
  shape, and the runtime supports them.
- **The provider catalog is genuinely good DX.** `setup --list-providers
  --json` answered "what can I run and what does it need?" in one call,
  including which providers need no credential (Ollama) — that is how we
  picked the offline path in minutes.

## What we would change

1. **Make the fast install path the documented path.** `uv` installed the
   tree ~3× faster than pip on a throttled connection, and pip's silence
   made it look broken. A one-line "slow network? use uv" note in the
   README would save first-time builders a long stall.
2. **Size the defaults to the machine.** An 8B default model + 60 s timeout
   is a poor first run on CPU-only hardware; even our hand-tuned 240 s
   provider timeout cancelled calls mid-generation (single calls took up
   to ~9 minutes at ~12 tokens/s prefill on ~1.5 vCPU). Detect RAM/CPU at
   `config init` time, or default Ollama to a 3B model with CPU-realistic
   timeouts and say why.
3. **Validate tool arguments before asking for approval, and make
   validation errors instructive.** A human (or `--yes`) can currently
   approve a write that validation then rejects for a missing argument.
   And when a call is rejected (`INVALID_ARGUMENT`), the model is not told
   what the expected signature is — our agent guessed `id` for a parameter
   named `issue_id` (the word its own docstring used) and never recovered.
   Naming parameters the way models naturally guess turned out to be
   load-bearing; the docs should warn about this, and the error should
   carry the expected argument names.
4. **Document the continuation contract.** Two behaviors cost us a run
   each and are nowhere in the docs: (a) a continuation turn must repeat
   the original task wording verbatim — rephrase it ("the next 2 issues")
   and the task-context guard refuses: *"I could not safely update the
   task conditions"*; (b) a turn can end with *"closure judgment
   unavailable; turn marked unverified and stopped"* **after** its writes
   landed, leaving the host to guess whether side effects happened. Stop
   messages should list the tool effects that already committed.
5. **Explain doctor findings in place.** A fresh-config doctor run should
   not surface an identity-bundle error without saying who needs to care.
   Every finding id deserves a one-line "what to do / safe to ignore when".
6. **Document the SDK's configuration resolution.** Profile naming
   (`openminion`), `config_path` vs. `OPENMINION_HOME`, and when `agent_id`
   is required are currently source-reading exercises.
7. **Document that `@tool` functions stay callable.** It makes the tool
   layer testable without a model — a pattern worth blessing officially,
   ideally with a short "testing your tools" docs page.
8. **Trim or layer the generated config.** ~300 lines is a lot to hand a
   new user when only a handful of fields matter on day one.
9. **A docs note for container/sandbox users:** if `NO_PROXY` contains
   bracketed IPv6 entries (common in sandboxes), httpx's env parsing
   breaks *all* provider calls — localhost included — with an
   `InvalidURL` error that surfaces as a generic provider failure. One
   line in a troubleshooting page would save hours.

## A note on model size

The SDK mechanics completed end-to-end on a 3B local model, but triage
*quality* is the model's ceiling: ours filed 3 of 5 issues as `other`
(a question, a typo, and a real bug), and twice wrote a meta next-action
("Record the triage decision … in the ledger."). Priorities were sensible
throughout. If the demo matters, spend the hardware on the model, not
the framework — the framework was never the bottleneck. (Well — except
turn budgets: on CPU, budget your turns by issues-per-turn, not by job.)

## Product thought

The gap TriageDesk had to fill itself was *idempotency across runs*: the
runtime gives durable sessions, but "which business objects are already
done?" is application state, so we kept our own ledger and made
`list_issues` ledger-aware. That ledger is also what made the multi-turn
continuation above safe — and it turned out to be the only reliable
memory in the system: when we asked the agent in a fresh process what it
had triaged, it answered "no issues were triaged yet" while the ledger
held all five records. A tiny built-in "work log" primitive —
append-only, tool-addressable, per-agent, and *fed back into later
turns' context* — would remove that boilerplate from a whole class of
batch agents like this one, and would have made the recall demo work.
