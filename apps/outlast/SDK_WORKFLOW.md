# How Outlast uses the OpenMinion SDK

OpenMinion does the two things an agent application cannot do without: it runs the model turn, and it carries messages between agents. Outlast adds what has to survive between those moments: the job, its finished steps, its retries and its one write. This page follows one piece of work through both, with the file and the SDK call at each stage.

Pinned version: `openminion==0.1.27` ([pyproject.toml](pyproject.toml)). What each building block did under test is in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md).

## One report, from message to ledger

The example is Farmhand ([examples/farmhand/](examples/farmhand)): a staff member's message about the day on a poultry farm becomes ledger rows the owner can trust. `make demo` runs exactly this path, offline, and kills the office in the middle.

```text
field side                              office
----------                              ------
Outbox.submit(key, method, input)
Deliverer  -- A2A call: submit -------> A2AWorkerEndpoint -> JobStore.accept     the job is on disk before the call returns
                                        Worker: read          Agent turn, typed
                                                check         code
                                                second_read   Agent turn, typed
                                                compare       code
                                                anomaly       code
                                                approve       waits for the owner if anything was flagged
                                                commit        ledger rows, written exactly once
Deliverer  -- A2A call: status -------> final state and result
on_final(key, outcome)                  the sender is told once
```

| Stage | What happens | OpenMinion building block | Where |
| --- | --- | --- | --- |
| 1. Send | The field side stores the report in its outbox, then a deliverer keeps submitting it until the office has answered | A2A direct `call`: an `Envelope` with an idempotency key, sent by `HTTPTransport` with a bearer token | [outlast/a2a_adapter.py](outlast/a2a_adapter.py) (`A2AClient.call`), [outlast/deliverer.py](outlast/deliverer.py) |
| 2. Accept | The office's endpoint hands the call to the job store. The job is durable before the reply goes back; a repeated submit gets the same job | `A2ARuntime` with `register_agent`, `A2AHTTPServer`, `SQLiteStateStore` | [outlast/a2a_adapter.py](outlast/a2a_adapter.py) (`A2AWorkerEndpoint`) |
| 3. Read | A worker thread runs the step `read`: one agent turn that turns the message into typed farm events | `Agent(instructions=..., output_type=ReportDraft, session_id=...)` as a context manager, then `agent.run(message, timeout_seconds=...)` | [examples/farmhand/office.py](examples/farmhand/office.py) (`agent_for`, `_reading`), [outlast/agent_turn.py](outlast/agent_turn.py) (`run_turn`) |
| 4. Record the turn | The typed output becomes the step's saved result. The turn's `session_id`, `run_id` and `thread_id` are stored beside the step | `result.output`, `result.text`, `result.session_id`, `result.run_id`, `result.thread_id` | [outlast/agent_turn.py](outlast/agent_turn.py) |
| 5. When the turn fails | The error decides what happens next: a provider error or a timeout is tried again after a backoff; a request the provider refuses for what it is (HTTP 413 and the like) ends the job at once; a reply of the wrong shape is read by a lenient reader in the same attempt, from the `raw_text` the SDK's error carries, and counts as a validation failure only when that reader cannot read it either | `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` and its `raw_text` | [outlast/errors.py](outlast/errors.py) (`classify`) |
| 6. Second reading | A second agent with other instructions reads the same message. Code compares the two readings field by field | A second `Agent`, a new `session_id` per attempt | [examples/farmhand/office.py](examples/farmhand/office.py), [examples/farmhand/reading.py](examples/farmhand/reading.py) |
| 7. Approve and commit | Anything code could not confirm goes to the owner and the job waits, across restarts. Then the rows are written once | None: these steps are Outlast's own, and no model step can write | [outlast/workflow.py](outlast/workflow.py), [examples/farmhand/ledger.py](examples/farmhand/ledger.py) |
| 8. Answer | The deliverer asks for the job's state until it is final, then tells the sender once | A2A direct `call` again | [outlast/deliverer.py](outlast/deliverer.py) |

## The turn itself

Every model step in the repository goes through one function, `run_turn` in [outlast/agent_turn.py](outlast/agent_turn.py). In short:

```python
with starting():                                   # one runtime is built at a time (finding U8)
    runtime = APIRuntime.from_config_path(None, logging_mode="interactive")
try:
    with factory(runtime=runtime) as agent:        # factory returns an openminion Agent(..., runtime=runtime)
        result = agent.run(message, timeout_seconds=timeout, session_id=session_id)
finally:
    runtime.close()                                # an Agent does not close a runtime it was given
```

Three things in it come from what the SDK showed under test:

- **A new `Agent` and a new session for every attempt.** A failed turn then leaves nothing behind for the next one (`test_turn_ok_records_ids_and_event`).
- **The timeout is given to `run`.** That is the one that ends a hung turn; the configuration value did not (`test_the_timeout_given_to_run_is_what_ends_a_slow_turn`).
- **The reply is read twice if it has to be.** On the live Portal most typed replies came back inside OpenMinion's own `respond` envelope, written as text, and the SDK refused them. `run_turn` takes the refused reply from `AgentOutputValidationError.raw_text`, opens the envelope and reads the answer, with no further request (`test_a_reply_refused_for_its_shape_is_read_by_the_lenient_reader_in_the_same_attempt`, [docs/results/live-portal.md](docs/results/live-portal.md)).
- **The runtime is built under a lock, and the turn runs outside it.** OpenMinion runs storage migrations whenever a runtime is built, with no lock, and two at once can fail or kill the process. Outlast builds the runtime itself with the public `APIRuntime.from_config_path`, which is the call an `Agent` makes for itself at its first run, and passes it in with `Agent(runtime=...)`. No private name of OpenMinion is used; a test reads the library and the examples for them. A factory that takes no `runtime` parameter still works: its whole turn then runs under the lock (`test_the_runtime_is_built_alone_and_the_turn_itself_is_not_held_back`, `test_a_factory_that_takes_no_runtime_has_its_whole_turn_run_alone`, [tests/unit/test_import_isolation.py](tests/unit/test_import_isolation.py)).

## Configuration

Each provider gets its own OpenMinion home, built by the SDK's own command and never the user's ([examples/long_brief/profiles.py](examples/long_brief/profiles.py)):

```bash
OPENMINION_HOME=<run folder>/home  openminion setup --provider cortensor-portal --model oss-20b --no-chat
```

| Profile | Preset | Used for |
| --- | --- | --- |
| `portal`, `portal-gemma4` | `cortensor-portal` | The live runs ([docs/results/live-portal.md](docs/results/live-portal.md)) |
| `groq` | `groq` | Tried live: Groq's free plan refuses the request ([docs/results/live-groq.md](docs/results/live-groq.md)) |
| `stub-portal` | `cortensor-portal`, pointed at a local stand-in model | The demo and every offline measurement of the Portal's behaviour: the preset's no-retry rule is OpenMinion's real code |
| `stub` | `custom-openai-compatible`, pointed at the stand-in | Tests, and the comparison with the SDK's own retries on |

The key is read from the environment. Setup and a turn that answers do not write it into the home or the run folder (`test_the_key_is_not_written_into_the_home`). A failed turn can: if a provider repeats the key in its error text, OpenMinion keeps that text in two of its state files in the home. Outlast removes secret values from every error text before it stores one, so its own files stay clean (`test_the_key_stays_out_of_outlasts_files_and_openminion_keeps_it_in_its_own`, [outlast/redact.py](outlast/redact.py)).

## Where OpenMinion is imported

| File | Imports | Why |
| --- | --- | --- |
| [examples/farmhand/office.py](examples/farmhand/office.py), [examples/long_brief/brief.py](examples/long_brief/brief.py), [examples/quickstart.py](examples/quickstart.py) | `from openminion import Agent` | The model turns |
| [outlast/agent_turn.py](outlast/agent_turn.py) | `from openminion import APIRuntime`, inside the one function that builds a runtime | The runtime every turn runs on, built one at a time |
| [outlast/a2a_adapter.py](outlast/a2a_adapter.py) | `A2ARuntime`, `A2AHTTPServer`, `HTTPTransport`, `Envelope`, `SQLiteStateStore`, `A2AError` | The only file of the library that touches the A2A module, which is not on OpenMinion's list of supported imports |
| [outlast/chaos/baseline.py](outlast/chaos/baseline.py) | The same A2A classes, and `MemoryAuditStore` | The benchmark's two stock arms: A2A background jobs used directly, to measure against |
| [outlast/chaos/workload.py](outlast/chaos/workload.py) | `RetryConfig` from `openminion.modules.llm.config`, inside one function | The benchmark reads OpenMinion's default number of retries from the installed package, so its simulated turns retry as the SDK would |

No other file of the library imports OpenMinion. [outlast/errors.py](outlast/errors.py) recognises the SDK's error classes by name, and a test pins those names against the real classes (`test_real_errors_classify`).

## Not used, on purpose

- **Tools in a workflow.** One call to a read-only tool makes a turn eight model requests (`test_a_turn_that_calls_one_read_only_tool_costs_eight_model_requests`). On a provider where nothing is retried every one of them is a chance to lose the turn, and live on the Portal each request took 69 to 145 seconds, so the readers have no tools and code checks what they return.
- **A2A background jobs for the work.** They lose work in five ways ([WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md), finding 1). Outlast uses one only for an optional live view, with a heartbeat thread.
- **`subagent()`, handoffs, memory, skills, scheduling.** Not needed by either example.
