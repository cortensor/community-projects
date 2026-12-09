# Sessions & Multi-user Apps

Source: https://www.openminion.com/docs/examples/python/sessions-and-multi-user/
Fetched: 2026-12-04

Sessions & Multi-user Apps
¶
An
Agent
receives an isolated generated session ID by default. Supply a stable ID when calls should share continuity.
from
openminion
import
Agent
with
Agent
(
session_id
=
"user-42"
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
"judge-clean-run"
,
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
The per-call
session_id
selects continuity for that call. It does not replace
agent.session_id
for later calls.
Run
sessions.py
:
python
examples/sdk/sessions.py
--session
user-42
Application rule
¶
Map one authenticated user, tenant, or independent test case to its own application-controlled session ID. Do not reuse a demo ID across unrelated users. Treat session IDs as routing identifiers, not authentication credentials.
Continue with
Sessions and History
for persisted runtime semantics.
