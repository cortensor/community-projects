# What We Learned

Product feedback from building Listing Brief on OpenMinion 0.1.26, 14 Dec 2026, Asia/Nicosia. Everything below we hit ourselves; versions and setups are stated. Run records: `docs/examples/`.

## 1. Small local models and the default `fallback` tool strategy

*Setup:* Ollama, qwen2.5:3b, `tool_call_strategy: fallback` (the default written by `config init --provider ollama`).

*Actual:* the model printed the tool call as text and used the wrong argument name (`file_name`), then kept re-printing it. The run ended with `repeated identical tool calls detected without reaching a final answer`.

*Expected:* a working tool call, as with `native`. Switching to `native` fixed this setup: the same model called `extract_fields` and `flag_entry_blockers` with correct arguments.

*Suggestion:* say in the Ollama provider docs that `native` is the better choice for tool-capable models such as Qwen2.5, or choose it by default when the model reports tool support.

## 2. `forced_tools` can hide the other tools on later requests

*Setup:* `forced_tools=["extract_fields"]` with five registered tools.

*Actual:* after the forced call, the next model request listed only `extract_fields`. The model could not call `submit_brief`, produced nothing usable, and the run failed with `EMPTY_PROVIDER_RESPONSE`. Without `forced_tools`, all five tools were listed.

*Suggestion:* document that `forced_tools` narrows the tool list, or keep the other tools available once the forced call has been made.

## 3. `EMPTY_PROVIDER_RESPONSE` is hard to act on

We saw it both when the tool list was narrowed (item 2) and when a 3B model's tool call could not be parsed. The message `Provider returned no usable response after configured retries` does not say which. Retries at low temperature repeat the same failure.

*Suggestion:* include the finish reason and whether the model output was empty or unparsed, and log the unparsed text at debug level.

## 4. Re-using a session id carries old tool results into the next run

*Actual:* we ran twice with the same `session_id`. The second run called no tools and answered from the first run's tool results. That is how sessions should work, but it makes repeat demos look like they used tools when they did not. Our CLI now creates a new session id each run.

*Suggestion:* a line in the quickstart, and `stats["tool_calls"]` examples that show how to check a run really called tools.

## 5. Each agent turn is many model calls with large prompts

A proxy in front of Ollama logged 9 model calls for one 4-tool task: entry, an intent classifier, tool selection, three follow-ups, finalization and a closure judge. System prompts were about 9,000 to 10,000 characters (2,500 to 4,500 prompt tokens). On CPU, qwen2.5:7b spent about 306 s of the 415 s run in these calls.

*Suggestion:* a documented lean mode for local models (fewer phases, shorter system prompt), or a way to see the per-phase call count and token use in `result.stats`.

## 6. Turn limit versus `timeout_seconds`

A CPU run stopped with `Stopped: turn time limit reached` while we passed `timeout_seconds=900` to `Agent.run`. We then raised `runtime.brain_turn_timeout_seconds` and `runtime.chat_turn_timeout_seconds` in `agents.json` (and the provider `timeout_seconds`) and the limit stopped biting. We did not isolate which key mattered.

*Suggestion:* say in the docs how `timeout_seconds` and these config keys interact.

## 7. `output_type` with a small model

With qwen2.5:3b, the final reply was prose and `output_type=ListingBrief` raised `AgentOutputValidationError`. Handing the result in through a tool (`submit_brief`) with Pydantic validation worked better for us, though the 3B model still failed to produce a parseable call in some tries. qwen2.5:7b succeeded in the run we recorded.

*Suggestion:* a documented pattern for structured results with models that cannot follow a plain-text JSON instruction.

## 8. Echo provider pitfalls (still true on 0.1.26)

Our two echo tests pass on 0.1.26: `forced_tools` still gives `tool_calls == 0` and a completed run on echo, and `model="echo:echo"` raises a configuration error that is neither `ProviderError` nor `TurnTimeoutError`. Echo can therefore pass for a tool-using run, and the two exception types in the quickstart do not cover that error. A default Agent run may also start a local daemon (we stop it by pid in tests).

## 9. Submission destination

The Hackathon #5 rules page still says the submission repository URL will be added before kickoff. In practice pull requests titled `[Hackathon #5] ...` go to `cortensor/community-projects` under `apps/`, with `README.md`, `STATUS.md`, `RELEASE.md` and a `PROJECTS.yml` entry. Naming that on the rules page and DoraHacks listing would save builders a search.

## What we did not do

We did not file an upstream issue or a fix pull request, and we did not test Portal or Gemma4.
