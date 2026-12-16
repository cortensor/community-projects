# What we learned

Feedback from building PR Conformance Radar on `openminion==0.1.26`, ordered by
how much time each item cost.

## 1. Fail at construction when there is no profile, and say how to fix it

`Agent(...)` builds happily with no configuration on disk. The failure arrives
on the first `run()`:

```
ConfigManagerError: config file not found: <path>/.openminion/agents.json
```

Two changes would remove a whole class of first-run confusion:

- raise at `Agent.__init__` when neither `runtime` nor `config_path` is given and
  no default profile exists, or expose `Agent.preflight()` that checks profile,
  credential variable and endpoint reachability without spending a model turn;
- put the next command in the message: `run openminion setup --provider ... --model ... --no-chat`.

Reproduce: `python -c "from openminion.api import Agent; Agent(instructions='x').run('hi')"` in a directory with no `.openminion/`.

## 2. Typed output needs a repair loop, or an option that provides one

The most common failure in a real run was not a wrong answer, it was a right
answer in the wrong shape: the model replied with a markdown heading and
`AgentOutputValidationError` fired. The exception carries `raw_text` and the
validation message, and `resume=True` continues the same thread, so this loop
fixes it:

```python
for attempt in range(3):
    try:
        run = agent.run(prompt if attempt == 0 else repair_prompt, resume=attempt > 0)
        break
    except AgentOutputValidationError as exc:
        last_error = exc
```

That is 10 lines every integrator will write. An `output_repair_attempts=2`
argument on `Agent` or `run` would make structured output reliable by default.

## 3. Keep values the program already knows out of the model's schema

`score` was a field of the typed model, and the model dropped it twice in a row
because the number was sitting in a tool result, not in its own reasoning. The
fix was to remove it from `ReviewVerdict` and attach it in the caller. The
structured-output docs would save people a debugging round by saying it plainly:
the typed model should hold judgement, and deterministic values should be merged
in afterwards.

## 4. Say that a decorated tool gets its own exposure profile

Reading `openminion/tools/decorator.py` shows that `@tool` installs a
`ToolExposureProfile` so the function becomes visible to the model; without that
profile a user tool sits outside the default-visible catalog and is never
called. This is the detail that decides whether a first-time integrator's tool
runs at all, and the tool decorator docs page does not mention it. One sentence
next to the `min_scope` table would do.

## 5. Validate the model id at setup time

`openminion setup` writes any `--model` string without checking it, and the
first turn is where you find out:

```
HTTP 404: This model models/gemini-2.5-flash is no longer available to new users.
Please update your code to use models/gemini-3.5-flash-lite
```

The good part: the provider's own message came through verbatim, which made it a
one-step fix. Keeping that behaviour matters more than hiding it. A
`setup --check` that sends one cheap request, or a note in `setup` output that
the model id is unverified, would move the discovery to the moment of
configuration.

## 6. A deterministic pre-pass makes the model's job small, and that is the win

Not an SDK defect, a design lesson worth writing down for other builders. When
the model was asked to both check nine rules and write a verdict, its answers
were inconsistent. When the rules moved into plain Python and the model was left
with "is the SDK use meaningful, and what is the one thing to tell this builder",
the run became short, cheap and repeatable. The same split applies to any review,
triage or monitoring agent built on this SDK: compute what can be computed, then
ask.

## 7. For the submission repo itself

With more than a hundred open pull requests in `cortensor/community-projects`,
the same gaps repeat: a demo file committed to the repo with no public link, a
`BUILDING_BLOCKS_TESTED.md` written as three lines, an `openminion` dependency
left unpinned. The deterministic pass in this project found those in seconds per
pull request, with no model involved. Running the same checklist as a GitHub
Action on every pull request, posting the table as a comment, would remove most
of the manual review rounds.

## 8. The progress callback is not the turn stream, and the difference is undocumented

`run_stream(..., on_delta=cb)` reads as "stream the turn", but what arrives is a
`PhaseStatus` (`openminion.phase-status.v1`): `status_key`, `label`,
`source_phase`, `step_index`, `llm_call_count`. The `TurnChunk` records the
schema constant names are only obtainable from `RuntimeTurnHandle.stream()`,
which the `Agent` facade never hands back. Anyone building a trace, a progress
UI or an audit log hits this in the first hour and has to read `api/agent.py` to
find out. One sentence on the `run_stream` docstring, or an
`Agent.turn_handle()` accessor, would settle it.

Reproduce: attach a callback that prints `type(chunk).__name__` and
`chunk.schema_version` for the first event of any turn; it prints `PhaseStatus`
and `openminion.phase-status.v1`, not `TurnChunk`.

## 9. The 90-second turn ceiling is invisible until it fires

A slow local model produced `TurnTimeoutError: Turn execution timed out after
90.00 seconds.` with no earlier warning, and `Agent.run()` has no timeout
argument at all; only `run_stream(timeout_seconds=...)` can raise it. On a CPU
provider that ceiling is easy to cross with a single tool-using turn. Either
expose `timeout_seconds` on `run()` too, or say the default in the `Agent`
signature docs. We surfaced it as a `--timeout` flag on our own CLI.

Reproduce: point the provider at a local Ollama model and run a turn that makes
one tool call on a slow machine, or set `timeout_seconds=1` on `run_stream`.

## 10. `setup` writes where you are standing

`openminion setup --provider ... --no-chat` wrote `./.openminion/agents.json` in
the current working directory rather than under `$HOME`, even with `HOME` set,
and the only signal is the absolute path it prints on success. Running the same
command from two directories silently produces two profiles, which is how a
`config file not found` can appear in a directory that looks configured. Tracked
upstream as #976; worth stating in the getting-started page until it changes.

Reproduce: `cd /tmp/a && HOME=/tmp/h openminion setup --provider ollama --no-chat`,
then look for `/tmp/a/.openminion/agents.json` and for nothing under `/tmp/h`.
