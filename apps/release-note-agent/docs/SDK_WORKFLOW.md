# SDK workflow

How the agent uses OpenMinion 0.1.26, step by step.

## 1. Tools are plain Python functions

```python
@tool(min_scope="READ_ONLY", idempotent=True)
def recent_commits(repo: str, count: int = 8) -> str:
    """Return the most recent commit subjects, one per line, newest first."""
```

The decorator registers the signature and docstring as the tool schema the model
sees. `min_scope="READ_ONLY"` tells the action policy this is a read, so it runs
without a prompt. `idempotent=True` marks it safe to repeat.

The write tool takes no scope and declares itself dangerous:

```python
@tool(dangerous=True)
def save_release_note(path: str, body: str) -> str:
```

Under the default policy that means confirmation before it runs.

## 2. The agent is constructed once and run inside a context manager

```python
with Agent(
    instructions=INSTRUCTIONS,
    tools=[recent_commits, changed_files, save_release_note],
    forced_tools=["recent_commits"],
    session_id="release-note-demo",
) as agent:
    result = agent.run(prompt, approval_callback=approval, timeout_seconds=180)
```

`forced_tools` makes the first tool call deterministic, so the run always starts
from real commit data instead of hoping the model decides to look. `session_id`
keeps one conversation across turns.

## 3. Approval is a callback

```python
def ask_approval(tool_name, args, approval_id, assume_yes):
    print(f"[approval] {tool_name}")
    for key, value in args.items():
        print(f"  {key}: {value}")
    return assume_yes or input("  approve? [y/N] ").strip().lower() in {"y", "yes"}
```

The callback receives the tool name, the exact arguments and an approval id, so
the operator sees the path and the body before anything is written. Returning
`False` ends the tool call; the runtime reports "Confirmation denied. The action
was not run."

## 4. Provider selection is configuration, not code

`openminion setup --provider openrouter --model ...` or `--provider ollama
--model ...` writes the agent config. The same script runs on either.
