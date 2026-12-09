# Sessions and History

Source: https://www.openminion.com/docs/guides/sessions-and-history/
Fetched: 2026-12-04

Sessions and History
¶
A session is the stable name you return to. OpenMinion keeps the deeper
conversation, thread, turn, and run records behind that handle so local work
does not become a stateless sequence of prompts.
Start and reopen a session
¶
One-shot turn:
openminion
run
"Summarize the repo state."
--session
docs-work
Interactive work:
openminion
--session
docs-work
Use the same session name later to resolve the same continuity chain.
Inside Focus,
/new
starts a fresh session,
/resume
selects durable history,
/rename <name>
assigns a runtime name that can later be resumed with
openminion --resume "<name>"
, and
/close
explicitly closes the active
session and releases its runtime context. Runtime names are scoped to the
current agent and directory and are separate from the standalone
sessctl
title field.
Active-turn steering
OpenMinion
0.1.25
can apply queued operator input at explicit active-turn
loop boundaries while preserving approval and turn-scoped continuity.
Inputs that cannot safely steer the active loop remain queued for the next
turn.
Choose the right continuity action
¶
You want to...
Use
Result
Return to a named workspace
--session docs-work
Resolves its current continuity chain
Continue the latest thread in a one-shot turn
--resume
Reuses the latest resolved thread
Start clean under the same session name
--reset-session
Creates a fresh thread without changing the session ID
Carry a bounded packet into another empty session
sessions continue
Creates an explicit, expiring handoff
Name the active interactive session
/rename docs-work
Stores a runtime name for later
--resume "docs-work"
lookup
Examples:
openminion
run
"Continue the previous thread."
\
--session
docs-work
\
--resume
openminion
run
"Start a clean branch of work."
\
--session
docs-work
\
--reset-session
Use resume for normal continuity. Use reset when old context is actively
confusing the next task.
Release boundary
Named sessions, resume/reset behavior, run inspection, transcript export,
continuation, context traces, token usage, and bounded sharing are
available in OpenMinion v0.1.25.
Continue into a new session
¶
Continuation is stricter than resume. It creates a bounded packet that can be
reviewed before it is applied to an empty target.
# Preview eligibility and redaction without writing.
openminion
sessions
continue
docs-work
\
--agent
default
\
--dry-run
\
--json
# Create a new target and apply the packet.
openminion
sessions
continue
docs-work
--agent
default
--json
# Or name an existing empty target.
openminion
sessions
continue
docs-work
\
--agent
default
\
--target-session
docs-work-next
\
--json
The current v1 contract requires the same source and target agent. Packets
expire after 24 hours by default, can be shortened, and cannot exceed seven
days. The target must be empty.
Browse and inspect history
¶
List sessions:
openminion
sessions
list
openminion
sessions
list
--agent
default
--limit
20
openminion
sessions
list
--json
Inspect runs and lifecycle events:
openminion
status
runs
--session-id
docs-work
openminion
status
run-events
\
--session-id
docs-work
\
--run-id
<run-id>
These answer whether a run started, retried, finished, or used a tool.
For one ordered session timeline that includes messages, durable lifecycle
events, tool calls, approvals, and terminal outcomes, use:
openminion
sessions
timeline
docs-work
openminion
sessions
timeline
docs-work
--limit
200
--json
Timeline output and telemetry invocation reports answer different questions:
the timeline is ordered session history, while telemetry aggregates one
invocation's execution, timing, usage, and correlation facts.
Inspect context and token decisions
¶
Use token status for persisted provider-usage facts:
openminion
status
tokens
--session-id
docs-work
openminion
status
tokens
\
--session-id
docs-work
\
--run-id
<run-id>
\
--json
The JSON response uses the versioned
openminion.token_usage.v1
envelope. It
does not reconstruct prompts. When a provider omits an explicit total but does
return input and output counts, OpenMinion marks their sum as
derived
and
reports it separately from provider-reported totals instead of disguising it as
provider data.
For a quick comparison across recent sessions:
openminion
status
tokens
--recent
10
openminion
status
tokens
--recent
10
--only-warnings
Inside Focus,
/cost
,
/tokens
, and
/tokens recent
expose the corresponding
session-oriented summaries without reconstructing prompt content.
Use context traces for inclusion, omission, and truncation decisions:
openminion
status
context-trace
--session
docs-work
openminion
status
context-trace
\
--session
docs-work
\
--turn
<turn-id>
\
--json
Context traces expose segment, bucket, action, and reason codes without
reconstructing private prompt text.
Share a bounded read-only view
¶
The local HTTP API provides short-lived, read-only session projections:
create a share with
POST /v1/sessions/{session_id}/shares
keep the returned bearer token private
read it with
GET /v1/session-shares/{share_id}
and an
Authorization: Bearer ...
header
revoke it with
DELETE /v1/session-shares/{share_id}
This is a local read-only projection, not a hosted public transcript link.
Tokens in query strings or cookies are rejected, and responses use no-store
and no-referrer policies. See
HTTP API
for request examples.
Export a transcript
¶
openminion
export
transcript
\
--session-id
docs-work
\
--format
md
openminion
export
transcript
\
--session-id
docs-work
\
--format
jsonl
\
--include-events
Use Markdown for human review and JSONL for scripts or downstream analysis.
Diagnose a confusing turn
¶
Gather the layers separately:
openminion
status
runs
--session-id
docs-work
openminion
status
run-events
--session-id
docs-work
--run-id
<run-id>
openminion
status
context-trace
--session
docs-work
--turn
<turn-id>
openminion
status
tokens
--session-id
docs-work
--run-id
<run-id>
openminion
export
transcript
--session-id
docs-work
--format
jsonl
--include-events
run events show lifecycle
context traces show selection decisions
token status shows persisted usage
the transcript shows user and assistant content
Do not treat one of these as a substitute for all the others.
Read next
¶
Turn & Session Lifecycle
Operations and Troubleshooting
CLI Commands
