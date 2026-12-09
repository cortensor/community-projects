# Turn & Session Lifecycle

Source: https://www.openminion.com/docs/concepts/turn-lifecycle/
Fetched: 2026-12-04

Turn & Session Lifecycle
¶
OpenMinion treats continuity as a first-class runtime concern. A turn is not just prompt in and text out. It is a routed, persisted, replayable unit with explicit thread and run state.
The identifier stack
¶
These identifiers show up throughout the runtime:
flowchart TD
    SESSION["session_id<br/>durable user-facing continuity handle"]
    CONV["conversation_id<br/>logical conversation identity"]
    THREAD["thread_id<br/>concrete branch inside a conversation"]
    RUN["gateway run_id<br/>lifecycle record for one execution attempt"]
    TRACE["API / daemon trace_id<br/>submission correlation id"]
    ATTACH["attach_id<br/>delivery ownership on a thread"]

    SESSION --> CONV --> THREAD --> RUN
    TRACE -. correlates with submission .-> RUN
    ATTACH -. applies to .-> THREAD
And during live execution:
trace_id
comes from the runtime-manager submission layer and is what the v1 API exposes for cancel and stream correlation.
run_id
is what the gateway writes into lifecycle events for the concrete assistant turn inside a thread.
attach_id
identifies the connected client attachment that is currently writing or waiting for delivery.
Direct
run_turn(...)
calls can still carry a
request_id
, but the public v1-style
trace_id
is mainly a manager-backed concept.
What each identifier is for
¶
Identifier
Purpose
session_id
Durable user-facing continuity key used by CLI/API entrypoints
conversation_id
Logical conversation key for thread resolution
thread_id
Concrete transcript branch inside a conversation
run_id
One execution attempt for one turn
trace_id
Submission correlation ID for manager-backed turns such as
/v1/turn
attach_id
Client attachment / delivery ownership identity
One turn, end to end
¶
Most public turn surfaces now follow one of two outer paths:
a direct
APIRuntime.run_turn(...)
call, sometimes reached through thin wrappers such as
api.turns.run_turn()
a manager-backed
APIRuntime.submit_turn(...)
submission used by
/v1/turn
and
/v1/turn/stream
From that point onward, both paths converge in
services/runtime/ingress.execute_runtime_turn(...)
, and the continuity flow is shared:
flowchart TD
    DIRECT["Direct run_turn(payload)"] --> INGRESS["runtime ingress"]
    SUBMIT["Manager submit_turn(payload)"] --> MANAGER["runtime manager"]
    MANAGER --> DAEMON["runtime/daemon.execute_turn()"] --> INGRESS
    INGRESS --> SESSION["Resolve or create session"]
    SESSION --> LIFE["Project current thread lifecycle"]
    LIFE --> DECIDE{"Routing decision"}

    DECIDE -->|replay| REPLAY["Return pending outbound response"]
    DECIDE -->|resume_thread| EXEC["Execute on resolved thread"]
    DECIDE -->|fork_thread| EXEC
    DECIDE -->|reject| ERROR["Raise attach or routing error"]

    EXEC --> ATTACH["Resolve attach role and emit thread.decision"]
    ATTACH --> QUEUED["Emit run.queued"]
    QUEUED --> CONTEXT["Build history + memory + retrieval context"]
    CONTEXT --> BRAIN["Run brain state machine"]
    BRAIN --> STREAM["Emit gateway stream events<br/>status / tool / budget / final"]
    STREAM --> PERSIST["Persist messages + lifecycle events"]
    PERSIST --> DELIVERY{"deliver result?"}
    DELIVERY -->|yes| SETTLED["response.delivered -> settled"]
    DELIVERY -->|no| HELD["response_ready_undelivered"]
At a high level, one turn goes through these stages:
The request enters through CLI, API, or another runtime surface.
The runtime ingress layer validates the payload, resolves the agent profile, and normalizes inbound metadata and timeout behavior.
On manager-backed paths,
services/runtime/daemon.py
converts the queued
TurnRequest
back into a runtime turn before execution continues.
The gateway resolves or creates the session, conversation, and thread state.
The gateway decides whether to replay, resume, fork, or reject the request.
History, memory context, and retrieval context are prepared.
The agent runtime executes the turn through the brain runner.
Outbound messages, run-state events, and thread-lifecycle events are persisted.
The result is delivered immediately or left as an undelivered pending response for replay later.
Thread states
¶
The runtime tracks whether a thread is active, settled, cancelled, or waiting
to deliver a result. The states most relevant to integrations are:
State
Meaning
awaiting_response
A user turn has been accepted and the assistant result is not final yet
response_ready_undelivered
The assistant result exists but the active attachment has not fully received or acknowledged it
settled
The latest result is complete and safe to leave idle
failed
The latest run failed without producing a final assistant result
cancel_requested
Cancellation has been asked for but not fully observed yet
cancelled
The active run was explicitly cancelled
detached
The client disconnected before delivery was fully resolved
Run states
¶
Within a thread, the run-state events move through a separate state machine:
flowchart LR
    QUEUED["queued"] --> RUNNING["running"]
    RUNNING --> WAITING["waiting_tool"]
    WAITING --> RUNNING
    RUNNING --> RESPONDING["responding"]
    RESPONDING --> COMPLETED["completed"]
    RUNNING --> FAILED["failed"]
    RESPONDING --> FAILED
    QUEUED --> CANCELLED["cancelled"]
    RUNNING --> CANCELLED
    WAITING --> CANCELLED
The exact events are written through
append_run_state_event(...)
in
services/runtime/run_status.py
.
Routing decisions
¶
When a new inbound message arrives, the gateway makes one of a small number of continuity decisions.
Decision
What it means
resume_thread
Continue the currently resolved thread
replay
Return the already-computed pending assistant response
fork_thread
Start a fresh thread branch inside the conversation
reject
Refuse the request, usually because of attach-role conflict or invalid continuity assumptions
In practical CLI/API usage:
--session
gives you a stable durable handle.
--resume
asks the runtime to keep using the latest resolved thread.
--reset-session
forces a fresh thread.
explicit
conversation_id
or
thread_id
lets an integration control continuity at a lower level.
if a replay is requested but the pending outbound message is gone, the runtime falls back to
resume_thread
.
Cross-session continuation is a separate flow
¶
Normal resume, replay, and fork decisions stay inside one session's continuity
chain. OpenMinion also provides an explicit continuation flow for carrying a
bounded, redacted packet into an empty session:
flowchart LR
    SOURCE["Source session"] --> PREVIEW["Preview eligibility + redaction"]
    PREVIEW --> CREATE["Create expiring continuation packet"]
    CREATE --> TARGET["Apply to empty target session"]
    TARGET --> NEXT["Run the next turn normally"]

    SOURCE -. "normal --resume" .-> SOURCE
The continuation packet is local, expiring, explicit, and auditable. In the
current v1 contract, source and target agents must match and the target must be
empty. This is not an automatic cross-agent handoff and does not replace
normal thread resume.
Use the CLI to preview it before writing:
openminion
sessions
continue
<source-session>
\
--agent
default
\
--dry-run
\
--json
Diagnostic and sharing side surfaces
¶
These released surfaces read or project persisted session state;
they do not create another turn path:
Surface
Purpose
status context-trace
Inspect structured include/omit/truncate decisions made while assembling model context
status tokens
Summarize persisted provider usage facts for a session or run
Session-share HTTP API
Expose a short-lived, revocable, read-only projection using bearer-only token transport
Context traces and token summaries avoid raw prompt reconstruction. Session
shares are local API projections, not hosted collaboration links.
Why replay exists
¶
Replay is important for safe retries.
If a client submits a turn, the assistant finishes, but the client disconnects before receiving the response, OpenMinion can replay that pending response instead of executing the turn again. This avoids duplicate side effects and keeps continuity sane.
Idempotency and retries
¶
OpenMinion also keeps idempotency records for some request paths. Combined with lifecycle-aware routing, this gives you two protections:
Duplicate requests can reuse cached/completed outcomes.
Pending assistant outputs can be replayed instead of rerun.
The idempotency record itself is handled in
GatewayService.handle_message()
when an idempotency key is supplied. Replay is a separate continuity decision made later by
GatewayTurnRunner
.
Recommended mental model
¶
Think of the continuity stack like this:
session_id
is the handle you usually work with.
conversation_id
and
thread_id
are how the runtime decides whether this is "the same discussion" or a new branch.
run_id
is the specific lifecycle execution attempt inside a thread.
trace_id
is the outer submission correlation you stream, inspect, or cancel from the v1 API.
Related pages
¶
Terminology
Execution Flow
Memory & Sessions
Runtime Surfaces
HTTP API
Sessions and History
Checkpoints and Replay
