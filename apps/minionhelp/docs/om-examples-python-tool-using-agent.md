# Tool-using Agent

Source: https://www.openminion.com/docs/examples/python/tool-using-agent/
Fetched: 2026-12-04

Tool-using Agent
¶
Use a decorated function when application code should provide a bounded capability directly to an
Agent
.
from
openminion
import
Agent
,
ProviderError
,
tool
@tool
(
min_scope
=
"READ_ONLY"
,
idempotent
=
True
)
def
lookup_order
(
order_id
:
str
)
->
str
:
"""Return the current status for one order."""
return
f
"order
{
order_id
}
: ready"
try
:
with
Agent
(
instructions
=
"Use lookup_order and answer in one sentence."
,
tools
=
[
lookup_order
],
forced_tools
=
[
"lookup_order"
],
session_id
=
"sdk-tool-example"
,
)
as
agent
:
result
=
agent
.
run
(
"Check order A-104"
)
print
(
result
.
text
)
except
ProviderError
as
exc
:
print
(
f
"provider failed:
{
exc
.
code
}
:
{
exc
.
message
}
"
)
@tool
derives the tool name, description, and validated argument schema from
the function.
min_scope="READ_ONLY"
and
idempotent=True
classify this lookup
for the approval policy.
forced_tools
requires the registered tool for the
run, which is useful for a first reproducible demo, but it does not bypass
policy. Remove it when the model should decide whether the tool is necessary.
Run the complete source example:
python
examples/sdk/tool_agent.py
A-104
python
examples/sdk/tool_agent.py
A-104
--model-choice
See
tool_agent.py
and
Tool System
.
Check before sharing
¶
Use annotations for every model-facing argument.
Keep the docstring specific enough for tool selection.
Declare
min_scope
,
idempotent
, and
dangerous
from the operation's real
  effects; tags and capabilities do not declare approval risk.
Do not expose secrets through defaults or return values.
Confirm the selected model supports the tool behavior you need.
Handle
ProviderError
separately from tool-domain failures.
