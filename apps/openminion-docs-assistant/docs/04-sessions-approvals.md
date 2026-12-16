# Sessions and approvals

## Sessions

An `Agent` gets a new isolated session ID by default. Pass one at
construction when the whole agent should share continuity, or override it
for one call:

```python
with Agent(session_id="team-demo") as agent:
    first = agent.run("Remember that the launch color is teal.")
    second = agent.run("What is the launch color?")
    isolated = agent.run("What is the launch color?", session_id="second-user")
```

Use stable IDs only when you intend to reuse history. Use a fresh ID for an
independent user, test case, or judging run. Two users who share a session
ID will see each other's history.

## Approvals

When a run pauses for policy confirmation, route the operator's answer to
the same thread. A second call without `thread_id` starts normal turn
routing and does not answer the waiting request:

```python
with Agent(session_id="approval-demo") as agent:
    pending = agent.run("Perform the configured action that requires approval.")
    if pending.thread_id:
        print(pending.text)
        decision = input("Allow this exact action? [yes/no] ")
        resolved = agent.run(decision, thread_id=pending.thread_id)
        print(resolved.text)
```

Only send an approval decision after your application has shown the exact
runtime request to the operator. `thread_id` preserves routing; it does not
approve an action by itself.

You can also pass an `approval_callback` to `run` or `run_stream`. The
callback receives `(tool_name, args, approval_id)` and returns `True` to
allow or `False` to deny. This project uses the callback form: the CLI
prints the exact tool call and asks the operator before anything is written.

## Timeouts and cancellation

- Pass `timeout_seconds=` to `run` or `run_stream` for a per-run deadline.
  A turn that exceeds it raises `TurnTimeoutError`.
- Provider request timeouts remain `ProviderError` failures; inspect `code`
  and `message` on the exception.
- Pass a thread event through `cancel_event=` to cancel a run from the
  caller side.

## Failure handling

Catch `ProviderError` for provider failures (for example a missing key, a
402 insufficient-balance error, or an unreachable endpoint) and
`TurnTimeoutError` for deadline expiry. Both are public exception types
exported from the `openminion` package root.
