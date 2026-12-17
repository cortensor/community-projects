# FirstBad field report: an OpenMinion agent that writes regression tests

FirstBad uses OpenMinion 0.1.27 to turn a bug report into a test, then checks that test against real releases. This
report covers what we tested in the SDK, what happened when a real model did the work, and what we changed because of
it. Every run mentioned here is listed in [EVIDENCE.md](EVIDENCE.md).

## Building Blocks Tested

| Block | How FirstBad uses it | What we saw |
| --- | --- | --- |
| `Agent(instructions=..., tools=[...], name=..., config_path=...)` | the test writer, with four tools | Works with any OpenAI-compatible provider by setting `providers.openai.base_url` and `model` in the config made by `openminion config init --provider openai`. `config_path` does not exist in 0.1.0, so code that passes it can't run there (the demo's "couldn't run" release). |
| `Agent.run(message, approval_callback=..., timeout_seconds=...)` | one turn per report | One real run on #251 stopped with `Stopped: turn time limit reached (300s/300s).` while FirstBad passed `timeout_seconds=600`. We could not reproduce it: with a fake model, a turn ran 483 s under the same timeout, and `OPENMINION_BRAIN_MAX_ELAPSED_MS=60000` did not stop a turn at 60 s. The cause is still unknown. |
| `@tool` with no options | `write_test` | OpenMinion treats it as a write with unknown reversibility and asks for approval (`allow_once`, `allow_session`, `deny`). Without an `approval_callback`, the prompt text came back as the turn's reply. FirstBad's callback allows saving the test, which runs nothing. |
| `@tool(dangerous=True)` + `approval_callback(tool_name, args, approval_id) -> bool` | `run_test`, which executes model-written code | Every call reaches the callback. FirstBad shows the code and asks the user, once per version of the test. A denied run never executes, and a test proves it ([`test_agent.py`](../tests/test_agent.py)). |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `list_releases` | No approval prompt, as documented. |
| `AgentRunResult.metadata["tool_results"]` | the ledger | Each tool result (`call_id`, `ok`, `data`) is recorded. FirstBad decides from this, not from the model's text. |
| `AgentRunResult.run_state` and run stats | saved in each report | Real runs report `llm_calls`, tokens and `tool_loop_termination_reason`. A run on openminion#251 used 10 model requests and 96,465 input tokens for 9 tool calls. `run_state` is `completed` even for turns that stopped unfinished; see [Bugs Found](#bugs-found). FirstBad never relies on it: it reads its own ledger. |
| `subagent(parent, instructions=..., tools=[], output_type=ChangeReason)` | the release-notes reader | Gives a typed `{quote, why}` in 3 model requests with no tool calls. In one real run, the model's reply failed validation: `AgentOutputValidationError: Reply did not validate against ChangeReason: 2 validation errors`. FirstBad reports that and keeps the rest of the answer. |
| `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` | raised to 300,000 for the test writer | With the default 100,000, a real run stopped with `I couldn't continue safely because the decision context exceeded the available token budget for this turn.` |
| OpenMinion as a package under test | the demo bisects 28 releases, 0.1.0 to 0.1.27 | All 28 install side by side. The #251 bug shows on 0.1.1 to 0.1.4, and 0.1.5 raises `ProviderError` as it should. |

## What We Learned

1. **The search is the easy part; the test is the hard part.** With a test a person wrote, FirstBad got #251 right
   every time. With a model writing the test, the same search gave a wrong or missing answer in all 9 runs that reached
   the model. On click#3458, where the issue included a complete script, the model's test was right both times.
2. **A test must be able to pass.** The worst result in our runs was a test that printed a help page and then always
   raised the symptom. It "reproduced" the bug on every release, and FirstBad reported a false range with exit code 0.
   Checking that a test fails on the reported release is not enough: FirstBad now rejects tests that plainly always
   fail, and calls a result unconfirmed if the test never passes on any release.
3. **"Couldn't run" has to be its own verdict, for models too.** On #251, the model's tests treated any exception as
   correct, so 0.1.0 and 0.1.1 looked fixed when they only lacked an argument. FirstBad now rejects a test that
   catches every error without re-raising, and the instructions say to catch only the expected error.
4. **Give model-written code nothing it doesn't need.** Our first real runs passed the whole environment to the test.
   The tests opened the live agent's OpenMinion database (`sqlite3.IntegrityError: UNIQUE constraint failed:
   messages.session_id, messages.append_seq`), and they could read the API key. Each test now gets an empty home
   folder and a short list of system variables.
5. **Agents explore with whatever tool you give them.** With only `run_test`, the model used tests to look at the
   package, which used up its writes and pushed it toward tests that always fail. A read-only `inspect_package` tool
   (search source, read a file, describe an object, print command help) fixed the exploring. It reaches only the
   package's own modules, because it runs without an approval prompt.
6. **SDK budgets shape what an agent can do.** The default token budget (100,000) ended a real test-writing run
   halfway; `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS` raises it. Another real run stopped at a 300 s turn limit we could
   not trace or reproduce.
9. **Don't trust a status field you haven't tested.** `run_state` said `completed` for turns that stopped unfinished
   in two different ways. Checking FirstBad's own ledger instead of the agent's status is what kept those turns from
   being read as success.
7. **Count model requests, not turns.** In our fake-model spike, one simple turn made about 8 model requests: memory
   extraction, two freshness checks, the tool call, a continuation, a closure check and a task restatement. The
   release-notes reader made 3 requests to return one small JSON object. That cost is invisible unless you read the
   run stats.
8. **Keep the failures.** We kept every attempt, including the wrong answers. Each fix in FirstBad came from a
   specific failed run. Those runs are the most useful evidence we have.

### Feedback for OpenMinion, most useful first

1. Make unfinished turns easier to spot: `run_state` is `completed` when `brain_status` is `error` or
   `waiting_user` (see Bugs Found). The maintainer says this is deliberate, since run completion is not evidence the
   work was done; document that next to `run_state`, and consider a `brain_status` field (our PR #1212).
2. Document the brain budget variables, such as `OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS`, next to `Agent`, and say how
   they relate to `timeout_seconds`. We found them by reading the source.
3. Retry a `subagent(output_type=...)` reply once when it fails validation, as a structured-output helper usually
   does.
4. Show the number of model requests a turn will make, or let a caller turn off the memory and freshness passes for
   tool-only agents.
5. When OpenMinion 0.1.4 opened a state database written by 0.1.27, it logged `storage schema drift detected
   (... expected_head=11, observed_head=16 ...)` and carried on; other runs on the same database failed with
   `sqlite3.IntegrityError`. Refusing to open a database from a newer release, with a clear message, would save time.

## Bugs Found

### In OpenMinion

- **`run_state` is `completed` for turns that stopped unfinished** (0.1.27, and the same code on `main` as of
  15 Dec 2026). [`repro/run_state_unfinished.py`](repro/run_state_unfinished.py) shows it in seconds, with a local
  fake model and no key:
  - `same`: the closure check gets no usable answer. The turn says "closure judgment unavailable; turn marked
    unverified and stopped", and `metadata["brain_status"]` is `error`.
  - `varied`: the turn stops at its 24-iteration budget and asks "Continue for up to 12 more iterations? (y/n)".
    `brain_status` is `waiting_user`.

  In both, `AgentRunResult.run_state` is `completed`. The cause is `_response_run_state` in
  `services/gateway/turn/flow_models.py`, which returns `failed` only when both brain status fields are `error`.
  Filed as [openminion#1207](https://github.com/openminion/openminion/issues/1207). The maintainer replied that this
  mapping is deliberate: run completion is not evidence the requested work was accomplished, and the brain status is
  already in `result.metadata`. So this is a documentation and usability finding more than a bug. Our PR
  [openminion#1212](https://github.com/openminion/openminion/pull/1212) (under review, not merged) proposes
  `AgentRunResult.brain_status` as a convenience projection of that metadata.
- **Unexplained 300 s stop.** One real run stopped at "turn time limit reached (300s/300s)" with
  `timeout_seconds=600`. Not reproduced, so not filed.

### In FirstBad, found by the real-model runs

| Found in | Problem | Fix |
| --- | --- | --- |
| first two runs | tests shared the live agent's home folder and could read the API key | empty home folder, no inherited secrets |
| first two runs | a test whose assertion lacked its symptom phrase was accepted, then failed the symptom check later | `write_test` rejects it at once |
| round 2, run 1 | the search hit its 40-check limit and dropped the bug it had already seen, so it answered "no tested release showed the bug" | a bug already seen is always kept |
| round 2, run 1 | "still broken" was reported as yes when the newest releases only couldn't run the test | reported as unknown |
| round 2, run 1 | rejected tests used up the model's four writes | rejections no longer count, with their own limit of 6 |
| round 3, run 1 | a test that always fails gave a false answer with exit code 0 | rejected at write time; results never shown passing are unconfirmed |
| round 3, run 2 | the agent ran out of tokens while exploring with tests | `inspect_package` tool; token budget raised |
| round 4, run 1 | tests treating every exception as correct made 0.1.0 and 0.1.1 look fixed | tests that catch everything are rejected |
| round 4, run 1 | the release-notes reader was not told what the bug was, and said so | it now gets the symptom and the report |
| code review | `inspect_package` could start any installed module | limited to the package's own modules |
| Windows run | a test opened `/dev/null` | uses `os.devnull` |

## The real-model runs, round by round

All runs used the same model through an OpenAI-compatible provider, on Windows 10 with Python 3.13 and openminion
0.1.27. The answer expected for #251 comes from the keyless demo (fixed in 0.1.5). For click#3458, it comes from the
issue and the reporter's own script (broke in 8.4.0, fixed in 8.4.1). Both were written down before round 5.

| Round | Code | Runs | Result |
| --- | --- | --- | --- |
| 1 | as first built | #251 x2 | bug not reproduced; tests collided with the live agent's database |
| 2 | isolated tests, symptom check | #251 x1 (3 more were blocked by GitHub's rate limit) | bug reproduced on 0.1.4, then a wrong final answer after the check limit |
| 3 | bug kept, unknown "latest", free rejections | #251 x2 | one false answer from an always-failing test; one ran out of tokens |
| 4 | `inspect_package`, unconfirmed results | #251 x2 | one partly right (fixed in 0.1.5 right, broke in 0.1.2 wrong); one gave no answer |
| 5 | hidden-error check, bug given to the notes reader | click#3458 x2, #251 x2 | click right both times; #251 no answer both times, with no false answer |

### What the model did on #251 in round 5

Both runs used all 10 inspections, then wrote a configuration file by hand instead of creating one with the package's
own command, despite the instruction to use the command. On 0.1.4 both tests stopped with `RuntimeError: inbound
authenticity denied (reason=invalid_channel, mode=warn)`. FirstBad gave no answer instead of a wrong one. The next
step is to let the agent see the fixed release while it writes the test, so it can confirm the test passes there.
