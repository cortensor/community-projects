# Tools

A tool is a normal Python function decorated with `@tool` and passed to the
agent in `tools=[...]`.

```python
from openminion import Agent, tool

@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""
    return f"order {order_id}: ready"

with Agent(
    instructions="Use lookup_order and answer in one sentence.",
    tools=[lookup_order],
    forced_tools=["lookup_order"],
    session_id="hackathon-demo",
) as agent:
    result = agent.run("Check order A-104", timeout_seconds=60)
    print(result.text)
```

## What the decorator records

- `min_scope`: the minimum permission scope the function needs, for example
  `READ_ONLY` for a lookup and a write scope for a function that changes
  files. Scopes feed the runtime approval policy.
- `idempotent`: whether calling the function twice has the same effect as
  calling it once. Mark lookups idempotent; never mark a function that
  appends, sends, or deletes as idempotent.
- `dangerous`: marks a function the runtime should treat as risky.
- `name`, `description`, `tags`, `capabilities`: optional metadata.

## Forcing a tool

`forced_tools=["lookup_order"]` makes the first demo exercise the tool
instead of leaving tool choice to the model. It does not bypass policy.
Remove `forced_tools` when the model should decide whether a tool is needed.

## Run-scoped exposure

`Agent` registers decorated functions only for the run and unregisters them
when the run ends. Registration cleanup does not remove tools or profiles
that existed before the run. Build deeper imports only against the package
root and `openminion.api`; deeper paths are implementation details and are
not covered by the public compatibility policy.

## Tool design used by this project

- `search_docs`, `read_doc`, and `list_docs` are `READ_ONLY` and
  idempotent: they only read the bundled Markdown corpus.
- `save_answer` is a write tool and is not idempotent: it creates a file
  under `outputs/`. It is the only tool that can trigger an approval
  request.
