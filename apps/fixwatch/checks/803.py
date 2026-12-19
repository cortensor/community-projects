"""#803 AgentOutputValidationError reports "Invalid JSON" when the recovered JSON object fails the schema.

Bug signal: coercing 'agent: {"sentiment": "neutral"}' into a model that also needs `summary`
raises with validation_error.errors() == [json_invalid] instead of [missing ('summary',)].
Fixed: the recovered object's error (missing summary) is the one raised.
Source: reporter's test adapted (calls Agent._coerce_output directly; no runtime or provider).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from pydantic import BaseModel

from openminion import Agent
from openminion.api.agent import AgentOutputValidationError


class Reply(BaseModel):
    summary: str
    sentiment: str


agent = Agent(name="agent", instructions="none", output_type=Reply)
try:
    agent._coerce_output('agent: {"sentiment": "neutral"}')
except AgentOutputValidationError as exc:
    errors = [(e["type"], e["loc"]) for e in exc.validation_error.errors()]
    if errors == [("missing", ("summary",))]:
        print(f"FIXED: errors={errors}")
        sys.exit(0)
    print(f"BUG: errors={errors} msg={str(exc)[:100]}")
    sys.exit(1)
print("unexpected: no AgentOutputValidationError raised")
sys.exit(3)
