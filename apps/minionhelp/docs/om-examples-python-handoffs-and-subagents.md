# Handoffs & Subagents

Source: https://www.openminion.com/docs/examples/python/handoffs-and-subagents/
Fetched: 2026-12-04

Handoffs & Subagents
¶
Use a handoff when the parent should expose a peer agent as a transfer tool. Use
subagent
when application code should create and call a bounded child directly.
Bounded subagent
¶
from
openminion
import
Agent
,
subagent
with
Agent
(
name
=
"coordinator"
)
as
parent
:
reviewer
=
subagent
(
parent
,
name
=
"reviewer"
,
instructions
=
"Review the request for factual gaps."
,
timeout_seconds
=
120
,
)
result
=
reviewer
.
run
(
"Review this launch plan."
)
The child reuses the parent's runtime but has isolated context. Closing it does not close the parent-owned runtime.
Peer handoff
¶
from
openminion
import
Agent
,
Handoff
with
Agent
(
name
=
"researcher"
)
as
researcher
:
with
Agent
(
name
=
"coordinator"
,
handoffs
=
[
Handoff
(
target
=
researcher
)],
forced_tools
=
[
"transfer_to_researcher"
],
)
as
coordinator
:
result
=
coordinator
.
run
(
"Research this bounded question."
)
Run both modes from
delegation.py
:
python
examples/sdk/delegation.py
--mode
subagent
python
examples/sdk/delegation.py
--mode
handoff
Delegation does not create unlimited autonomous workers. Keep tools, timeouts, memory posture, and expected handback explicit. See
Multi-agent
.
