# SDK workflow

The program is small on purpose. The model is used for one decision, and
everything that can be checked mechanically is checked before the model is
asked anything.

## 1. Tools

Three plain functions, decorated once:

```python
from openminion import tool

@tool(min_scope="READ_ONLY", idempotent=True)
def check_pull(repo: str, pr_number: int) -> dict:
    """Run the deterministic Hackathon #5 checklist against one pull request."""
```

`min_scope="READ_ONLY"` tells the runtime the tool has no side effects, so it
runs without a confirmation. `save_review` is left at the default scope, so the
runtime asks the operator before it writes a file.

## 2. Typed answer

```python
class ReviewVerdict(BaseModel):
    pr_number: int
    verdict: Literal["ready", "needs_work", "blocked"]
    score: int
    sdk_usage: str
    blocking_gaps: list[str]
    reviewer_note: str
```

The agent is built with `output_type=ReviewVerdict`, so the run returns a
validated object at `result.output`. Invalid model output raises
`AgentOutputValidationError` and keeps the rejected text in `raw_text`.

## 3. Agent and handoff

```python
feedback_writer = Agent(name="feedback_writer", instructions="...")
agent = Agent(
    name="pr_conformance",
    instructions=INSTRUCTIONS,
    output_type=ReviewVerdict,
    tools=[list_open_pulls, check_pull, save_review],
    handoffs=[Handoff(target=feedback_writer, name="draft_builder_note", description="...")],
)
```

The handoff shows up as an extra tool, `draft_builder_note`, which the agent can
call when it wants the note rewritten shorter.

## 4. Run

```python
with agent:
    result = agent.run("Review pull request #171 ...")
print(result.output.verdict, result.output.reviewer_note)
```

`result` also carries `run_id`, `session_id`, `thread_id`, `stats` and the raw
payload, which is what the CLI prints when a run fails.

## 5. Where the model is not used

`pr-conformance check` never builds an `Agent`. It reads the pull request and
prints the checklist table. That path is what the tests cover and what the
fixture reproduces offline.
