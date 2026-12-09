# Streaming & Progress

Source: https://www.openminion.com/docs/examples/python/streaming-and-progress/
Fetched: 2026-12-04

Streaming & Progress
¶
run_stream
performs one synchronous run and forwards progress events to a callback. It returns the same final
AgentRunResult
shape as
run
.
from
typing
import
Any
from
openminion
import
Agent
def
on_delta
(
event
:
dict
[
str
,
Any
])
->
None
:
kind
=
event
.
get
(
"kind"
)
or
event
.
get
(
"type"
)
or
"progress"
print
(
f
"[
{
kind
}
]
{
event
}
"
)
with
Agent
()
as
agent
:
result
=
agent
.
run_stream
(
"Explain MCP briefly."
,
on_delta
=
on_delta
,
)
print
(
result
.
text
)
This API is not an async iterator or a raw provider-token generator. Events reflect runtime progress; exact provider token streaming remains adapter-dependent.
Run
streaming_progress.py
:
python
examples/sdk/streaming_progress.py
Use callbacks for logs, terminal progress, or an application event bridge. Keep final application state tied to the returned result rather than assuming every provider emits the same intermediate events.
Use
Submitted Turn Streaming
when the application
needs an iterator, cancellation, or explicit approval resolution instead of a
synchronous callback.
