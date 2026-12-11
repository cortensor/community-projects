"""Bug 2: structured output recovery.

(A) Only the first decodable JSON object is tried: a valid object after another JSON object is
    never recovered.
(B) A non-pydantic generic output_type such as list[Item] is "coerced" with output_type(text),
    which for list[...] is list(str): the caller silently gets a list of characters.
Runs on the offline `echo` provider (it replies with the user's text).
"""
import json
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("OPENMINION_HOME", tempfile.mkdtemp(prefix="om-bug2-"))
subprocess.run([os.path.join(os.path.dirname(sys.executable), "openminion"), "config", "init"],
               check=True, capture_output=True)

from pydantic import BaseModel  # noqa: E402

from openminion import Agent, AgentOutputValidationError  # noqa: E402


class Item(BaseModel):
    name: str


def run(output_type, text):
    with Agent(output_type=output_type) as agent:
        try:
            out = agent.run(text).output
            return f"returned {type(out).__name__}: {out!r}"[:120]
        except AgentOutputValidationError as exc:
            return f"raised AgentOutputValidationError: {str(exc).splitlines()[0]}"[:120]


ITEM = json.dumps({"name": "x"})
print("A control (one object):        ", run(Item, ITEM))
print("A prose then the object:       ", run(Item, "Answer: " + ITEM))
print("A other object, then the object:", run(Item, '{"draft": true} final: ' + ITEM))
print("B control list[Item] by hand:   ", [Item(**d) for d in json.loads("[" + ITEM + "]")])
print("B output_type=list[Item]:       ", run(list[Item], "[" + ITEM + "]"))
