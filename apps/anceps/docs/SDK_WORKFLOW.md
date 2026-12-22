# OpenMinion SDK workflow

Anceps uses OpenMinion 0.1.27 as the runtime for every agent. The code is in the [Anceps repository](https://github.com/Dominion116/anceps) under `server/anceps/`.

## One function for every agent

All SDK calls go through `run_role` in `runner_sdk.py`. It opens one `Agent`, runs one turn, and returns. The shape is:

```python
with Agent(
    config_path=config_path(),
    agent_id=spec.agent_id,            # picks the Claude model through the agent profile
    instructions=instructions,
    tools=tools,                        # one submit tool for this role
    forced_tools=[tool_name],
    session_id=f"{role}-{agent}-{uuid.uuid4().hex[:10]}",   # a new session every time
) as session:
    session.run(
        text,
        timeout_seconds=timeout,
        approval_callback=_callback(kind, sink, context, approval),
        cancel_event=sink.done,         # stop as soon as the submit tool has run
    )
```

## The roles

| Role | Model | Tool it must call | Returns |
| --- | --- | --- | --- |
| Framer | Haiku 5.5 | `submit_contract` | The input and output fields, which the person confirms |
| Builders A, B, C, D | Sonnet 5.5, Haiku 5.5, Haiku 4.5, Haiku 5.5 | `submit_program` | A small program and the assumptions it made |
| Prober | Haiku 5.5 | `submit_inputs` | Test inputs, each with a reason |
| Reader | Sonnet 5.5 | `submit_finding` | The quoted sentence, the readings and a question |
| Editor | Sonnet 5.5 | `propose_edit` | Replacement wording, which needs approval |

## How the loop uses it

1. The framer reads the spec and the person confirms the fields.
2. Four builders each get a new session and write a program. They never see each other's work.
3. The prober proposes inputs, and plain code adds edge variations.
4. Code runs every program on every input in a QuickJS sandbox, compares the answers, groups the splits and shrinks each one to its simplest input. No model is involved in the comparison.
5. The reader explains the top splits. Code checks that the quoted sentence appears in the spec word for word.
6. The person chooses a reading. The editor proposes new wording through `propose_edit`, which is `dangerous=True`, so OpenMinion pauses and calls `approval_callback` with the old and new wording. The spec changes only if the person approves.
7. Four new builders see only the corrected spec. Code checks that they now give the person's chosen answer on the input that caused the split.

## Rules we added around the SDK

- A step succeeds only when our tool really ran. A turn that ends in plain text is retried once in a new session.
- The model name reported by the provider is checked against the one the role was given.
- Memory capture is switched off for our agents. Tools that only read or submit use `min_scope="READ_ONLY"`.
- Keys are read from the environment and stripped from anything stored or shown.

The problems we found in the SDK are in [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) and [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).
