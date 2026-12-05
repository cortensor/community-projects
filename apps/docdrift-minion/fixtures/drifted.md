# Quickstart (seeded fixture)

This page is test input for docdrift. The scan must flag exactly three claims:
the `frobnicate` command, the `--turbo` flag and the `TurnWidget` import.

Create a demo config, then a room:

```bash
openminion config init --provider echo
openminion frobnicate --fast
openminion config init --provider echo --turbo
$ uv run openminion \
    --home-root "$PWD" \
    room create --name demo
```

Build an agent and a runtime:

```python
from openminion import Agent
from openminion.api import (
    APIRuntime,
    TurnWidget,  # removed
)

skill = Agent(instructions="Answer briefly.")
```
