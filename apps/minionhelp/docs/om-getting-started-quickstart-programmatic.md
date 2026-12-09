# Python SDK Quickstart

Source: https://www.openminion.com/docs/getting-started/quickstart-programmatic/
Fetched: 2026-12-04

Python SDK Quickstart
¶
This path takes you from an empty folder to a small tool-using agent that
another developer can reproduce. It uses the published
OpenMinion
0.1.25
SDK.
What you will build
¶
The example:
exposes a normal Python function as a model-callable tool,
keeps the run in an explicit session,
returns the answer to your Python process,
closes the runtime cleanly, and
reports provider failures and turn deadlines through public exception types.
Allow about ten minutes if you already have a supported model-provider key.
1. Install the released SDK
¶
Release
0.1.25
includes decorated callable tools, isolated sessions, project
and profile configuration, context-manager cleanup, result-only delivery,
structured-output decoding, per-run timeout, approval and cancellation
controls, typed submitted-turn streaming, PEP 561 metadata, run-scoped tool
exposure, and root-level
ProviderError
and
TurnTimeoutError
.
Create an environment and install the release:
python3.11
-m
venv
.venv
source
.venv/bin/activate
python
-m
pip
install
--upgrade
pip
python
-m
pip
install
"openminion==0.1.25"
Verify the expected API before writing your app:
python
-c
"from openminion import Agent, ProviderError, TurnTimeoutError, tool; from openminion.api import RuntimeTurnHandle, TurnResponse; print('SDK 0.1.25 ready')"
For a reproducible project, put the same version in
requirements.txt
:
openminion==0.1.25
2. Configure one real provider
¶
Run guided setup and choose the model backend you plan to demo:
openminion
setup
--no-chat
openminion
doctor
--check-turn
Keep provider credentials in environment variables, not in source files. See
Configuration
and
Providers
for provider-specific names and model settings.
For a credential-free configuration check, use the echo provider:
openminion
config
init
--provider
echo
--force
openminion
run
"hello"
Echo verifies configuration, storage, and the local runtime. It does not call a
model and cannot prove model-selected tool use, so switch to a tool-capable
model before running the complete example.
3. Build one tool-using agent
¶
Create
app.py
:
from
openminion
import
Agent
,
ProviderError
,
TurnTimeoutError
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
"hackathon-demo"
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
,
timeout_seconds
=
60
)
print
(
result
.
text
)
print
(
f
"session=
{
result
.
session_id
}
"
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
except
TurnTimeoutError
as
exc
:
print
(
f
"turn timed out:
{
exc
}
"
)
Run it:
python
app.py
min_scope="READ_ONLY"
and
idempotent=True
classify this lookup for the
approval policy.
forced_tools
makes the first demo exercise the tool instead
of leaving tool choice to the model; it does not bypass policy. Remove
forced_tools
when the model should decide whether the tool is needed.
Agent
creates its runtime lazily, registers and exposes the decorated function
only for the run, returns the result without console delivery, and closes the
runtime when the
with
block ends. Registration cleanup does not remove tools
or profiles that existed before the run.
4. Continue a session
¶
An
Agent
gets a new isolated session ID by default. Pass one at construction
when the whole agent should share continuity, or override it for one call:
with
Agent
(
session_id
=
"team-demo"
)
as
agent
:
first
=
agent
.
run
(
"Remember that the launch color is teal."
)
second
=
agent
.
run
(
"What is the launch color?"
)
isolated
=
agent
.
run
(
"What is the launch color?"
,
session_id
=
"second-user"
)
print
(
first
.
session_id
)
print
(
second
.
session_id
)
print
(
isolated
.
session_id
)
Use stable IDs only when you intend to reuse history. Use a fresh ID for an
independent user, test case, or judging run.
5. Answer a waiting confirmation
¶
When a run pauses for policy confirmation, route the operator's answer to the
same thread. A second call without
thread_id
starts normal turn routing and
does not answer the waiting request.
with
Agent
(
session_id
=
"approval-demo"
)
as
agent
:
pending
=
agent
.
run
(
"Perform the configured action that requires approval."
)
if
pending
.
thread_id
:
print
(
pending
.
text
)
decision
=
input
(
"Allow this exact action? [yes/no] "
)
resolved
=
agent
.
run
(
decision
,
thread_id
=
pending
.
thread_id
)
print
(
resolved
.
text
)
Only send an approval decision after your application has shown the exact
runtime request to the operator.
thread_id
preserves routing; it does not
approve an action by itself.
6. Add typed output
¶
Use a Pydantic model when the rest of your application needs a validated
result instead of free text:
from
pydantic
import
BaseModel
from
openminion
import
Agent
,
AgentOutputValidationError
class
Review
(
BaseModel
):
decision
:
str
reason
:
str
try
:
with
Agent
(
instructions
=
"Return JSON matching the requested schema."
,
output_type
=
Review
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
"Approve a demo with passing tests."
)
print
(
result
.
output
.
decision
)
except
AgentOutputValidationError
as
exc
:
print
(
exc
.
raw_text
)
Validation failures preserve the raw model text on the exception. They do not
silently invent a valid object.
SDK capability map
¶
Need
Public API
Plain text result
Agent(...).run(message).text
Normal Python function as a tool
Decorate it with
@tool
, then pass it in
tools=[...]
Require a tool for one agent
Pass its registered name in
forced_tools=[...]
Isolated continuity
Let
Agent
create a session ID, or pass
session_id=
Per-request continuity
Call
agent.run(message, session_id="...")
Resume one waiting thread
Read
result.thread_id
, then pass it to the next
run
or
run_stream
call
Project-owned config
Pass
config_path="path/to/agents.json"
Configured agent profile
Pass
agent_id="reviewer"
Explicit model override
Pass
model="provider:model"
Structured output
Pass a Pydantic model as
output_type=
and read
result.output
Progress events
Use
run_stream(..., on_delta=callback)
Per-run deadline
Pass
timeout_seconds=
to
run
or
run_stream
Approval handling
Pass
approval_callback=
to
run
or
run_stream
Caller cancellation
Pass a thread event through
cancel_event=
Provider failure handling
Catch
ProviderError
and inspect
code
,
message
, and structured
details
Turn deadline handling
Catch
TurnTimeoutError
; provider request timeouts remain
ProviderError
failures
Run identity and facts
Read
id
,
session_id
,
thread_id
,
run_id
,
run_state
,
metadata
, and
stats
from
AgentRunResult
when available
Application-owned runtime
Construct
APIRuntime
and pass it as
runtime=
Structural event stream
Call
APIRuntime.submit_turn(payload=...)
, then use the returned handle's
stream()
and
result()
methods
In-flight approval or cancellation
Call
RuntimeTurnHandle.resolve_approval(...)
or
cancel()
Peer delegation
Add
Handoff(target=other_agent)
to
handoffs=[...]
Bounded child agent
Call
subagent(parent, ...)
to reuse the parent's runtime with isolated child context
run_stream
is a synchronous run with progress callbacks, not an async
iterator or token generator. It returns the same final
AgentRunResult
shape
as
run
.
Do not pass both
runtime=
and
config_path=
. A runtime supplied by your
application remains application-owned; closing the
Agent
does not close it.
For a typed structural event stream with explicit approval and cancellation
control, continue to
Submitted Turn Streaming
.
To turn these SDK calls into a product with application-owned state and
workflows, continue to
Build an agentic application
.
Use the lower-level runtime
¶
Use
APIRuntime
when your application needs direct control over payloads,
continuity, and lifecycle instead of the higher-level
Agent
facade:
from
openminion
import
APIRuntime
runtime
=
APIRuntime
.
from_config_path
(
None
)
try
:
result
=
runtime
.
run_turn
(
payload
=
{
"message"
:
"Explain MCP in one sentence."
,
"session_id"
:
"released-sdk-demo"
,
"deliver"
:
False
,
}
)
print
(
result
[
"body"
])
finally
:
runtime
.
close
()
Both this path and the decorated-function
Agent
example are part of
openminion==0.1.25
.
Troubleshooting
¶
Symptom
Check
A documented public import is missing
Check
openminion version
and confirm the active environment is running
0.1.25
.
Agent
rejects
session_id
,
thread_id
,
config_path
, or a decorated function
Confirm the active virtual environment and reinstall
openminion==0.1.25
.
A turn exceeds
timeout_seconds
Catch
TurnTimeoutError
; increase the caller-owned deadline only after checking provider and tool latency.
No provider or model is configured
Run
openminion setup --no-chat
, then
openminion doctor --check-turn
.
The model answers without calling the tool
Keep
forced_tools=["lookup_order"]
for the first demo and use a model with tool-call support.
A typed result fails validation
Inspect
AgentOutputValidationError.raw_text
; tighten the instruction or use a provider with reliable structured output.
Two users appear to share history
Give each user or test its own
session_id
. Do not reuse a demo continuity key accidentally.
Share-ready checklist
¶
Before you hand the project to someone else:
Keep
openminion==0.1.25
in your dependency file.
Document the provider and model you tested without committing its secret.
Run setup,
doctor --check-turn
, and the app in a fresh virtual environment.
Declare each tool's minimum scope and reversibility from its real effects.
Use an explicit session ID strategy for each user or test.
Show a real tool result, not only an echo-provider wiring check.
Handle
ProviderError
,
TurnTimeoutError
, and structured-output failure visibly.
Link to the
Development Status
instead
   of claiming finished hands-off autonomy.
Supported imports
¶
Build against the package root and
openminion.api
. Deeper imports under
openminion.modules
,
openminion.services
, and most of
openminion.tools
are
implementation details and are not covered by the public compatibility policy.
See
OpenMinion API
for the exact released
symbols, signatures, result fields, lifecycle rules, and delegation behavior.
Read next
¶
Examples & Recipes
for runnable SDK and provider patterns
OpenMinion API
for the complete public Python API
Tool System
for exposure, policy, and approval rules
Sessions and History
for persisted continuity
Multi-agent
for runtime rooms and broader delegation workflows
Observability
for traces and runtime signals
Production
before embedding the runtime in a long-lived service
