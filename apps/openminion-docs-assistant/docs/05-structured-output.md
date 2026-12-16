# Structured output

Use a Pydantic model when the rest of your application needs a validated
result instead of free text:

```python
from pydantic import BaseModel
from openminion import Agent, AgentOutputValidationError

class Review(BaseModel):
    decision: str
    reason: str

try:
    with Agent(
        instructions="Return JSON matching the requested schema.",
        output_type=Review,
    ) as agent:
        result = agent.run("Approve a demo with passing tests.")
        print(result.output.decision)
except AgentOutputValidationError as exc:
    print(exc.raw_text)
```

Validation failures preserve the raw model text on the exception. They do
not silently invent a valid object.

## What the result carries

`Agent.run` returns an `AgentRunResult` with these fields:

| Field | Meaning |
| --- | --- |
| `output` | The validated typed object when `output_type` is set |
| `text` | The plain-text reply |
| `raw` | The raw run payload |
| `run_id` | The run identifier |
| `session_id` | The session this turn belonged to |
| `thread_id` | Set when the run is waiting on an approval decision |
| `run_state` | The run state string |
| `metadata`, `stats` | Extra run metadata and token/latency stats |

## Streaming

`run_stream(..., on_delta=callback)` is a synchronous run with progress
callbacks, not an async iterator or token generator. It returns the same
final `AgentRunResult` shape as `run`.

## Structured output used by this project

This assistant declares an `Answer` model with three fields:

- `answer`: the answer text.
- `sources`: the doc files the answer was drawn from, as relative paths.
- `confidence`: `high`, `medium`, or `low`, judged by the agent from how
  directly the docs cover the question.

The CLI prints the validated object, not a free-form guess at the shape.
