# Execution Flow

Source: https://www.openminion.com/docs/concepts/execution-flow/
Fetched: 2026-12-04

Execution Flow
¶
OpenMinion has one shared turn path, but not every surface reaches it in exactly
the same way. This page traces the current request path from entry surface to
durable result.
Shared turn path
¶
flowchart TD
    CLI["CLI surfaces<br/>interactive / run / room / gateway"]
    API["HTTP API<br/>POST /v1/turn"]
    DIRECT["Direct runtime call<br/>APIRuntime.run_turn(...)"]
    SUBMIT["Manager-backed submission<br/>APIRuntime.submit_turn(...)"]
    INGRESS["services/runtime/ingress/"]
    MANAGER["AgentRuntimeManager"]
    DAEMON["services/runtime/daemon.py"]
    GATEWAY["GatewayService.run_once()"]
    TURN["GatewayTurnRunner.run()"]
    BRIDGE["BrainBridgeService"]
    RUNNER["BrainRunner<br/>runner/coordinator.py"]
    ENTRY["modules/brain/execution/entry.py"]
    TOOLS["ToolRegistry"]
    LLM["Provider adapters"]
    STATE["Sessions / memory / retrieval / storage"]

    CLI --> DIRECT
    CLI -. daemon-backed clients .-> SUBMIT
    API --> SUBMIT
    DIRECT --> INGRESS
    SUBMIT --> INGRESS
    INGRESS -->|submit_turn_payload| MANAGER --> DAEMON -->|runtime_turn_request_from_manager_request| INGRESS
    INGRESS -->|execute_runtime_turn| GATEWAY --> TURN --> BRIDGE --> RUNNER --> ENTRY
    TURN --> STATE
    ENTRY --> TOOLS
    ENTRY --> LLM
    TOOLS --> STATE
The important convergence point is the ingress layer:
APIRuntime.run_turn()
uses
services/runtime/ingress.run_turn_payload()
.
APIRuntime.submit_turn()
uses
services/runtime/ingress.submit_turn_payload()
.
manager-backed work is converted back into a runtime turn in
services/runtime/daemon.py
and re-enters
execute_runtime_turn()
.
both paths converge on
GatewayService.run_once()
,
GatewayTurnRunner
, the brain bridge, and the same brain runner.
api/turns.py
still exists as a thin compatibility wrapper, but turn
normalization now lives in
services/runtime/ingress/
.
Brain execution inside the shared turn path
¶
Once the gateway has assembled context and handed the turn to the brain bridge, the brain runner owns the governed execution loop.
flowchart TD
    GATEWAY["GatewayTurnRunner"]
    BRIDGE["BrainBridgeService"]
    RUN["BrainRunner.run(trigger)"]
    TRIGGER{"trigger"}
    LOOP["run_until_idle()<br/>run_step() loop"]
    DECIDE["DECIDE"]
    ROUTE{"decision-visible route"}
    RESP["respond"]
    ACT["act"]
    RESOLVE["bootstrap/resolve.py"]
    DIRECT["execution/dispatch.py"]
    HANDLERS["general / coding / research / orchestrate / delegated"]
    STATUS{"working status"}
    WAIT["waiting_user"]
    JOB["job_pending"]
    DONE["done / error / stopped"]

    GATEWAY --> BRIDGE --> RUN --> TRIGGER
    TRIGGER -->|user_input| LOOP
    TRIGGER -->|plan_continuation| LOOP
    TRIGGER -->|idle_tick| LOOP
    LOOP --> DECIDE --> ROUTE
    ROUTE --> RESP --> STATUS
    ROUTE --> ACT --> RESOLVE --> DIRECT --> HANDLERS --> STATUS
    STATUS -->|continue / active| LOOP
    STATUS --> WAIT
    STATUS --> JOB
    STATUS --> DONE
A few details matter here:
the canonical runner owner is
modules/brain/runner/coordinator.py
;
StateMachineRunner
remains an alias of
BrainRunner
there
the current decision-visible routes are only
respond
and
act
act
is refined internally through
act_profile
and
execution_target.kind
current triggers include
user_input
,
plan_continuation
, and
idle_tick
waiting_user
and
job_pending
are normal runtime states, not exceptional cases
Public routes and act dispatch
¶
OpenMinion intentionally keeps the public route contract small while allowing richer execution behavior underneath.
flowchart LR
    DECISION["model decision"]
    PUBLIC{"public route"}
    RESP["respond"]
    RESPKIND["respond_kind<br/>answer / clarify"]
    ACT["act"]
    PROFILE["act_profile<br/>general / coding / research / orchestrate"]
    TARGET["execution_target.kind<br/>local / delegated"]
    INTERNAL["execution strategy"]

    DECISION --> PUBLIC
    PUBLIC --> RESP --> RESPKIND
    PUBLIC --> ACT --> PROFILE --> INTERNAL
    ACT --> TARGET --> INTERNAL
Inside
act
,
bootstrap/resolve.py
and
execution/dispatch.py
select the
concrete execution strategy. Diagnostics map those branches back to the stable
route surface, with fields such as
act_profile
or
execution_target
when
needed.
/v1/turn
request path
¶
sequenceDiagram
    participant C as Client
    participant R as api/routes/turns.py
    participant CORE as api/core/turn_execution.py
    participant RT as APIRuntime
    participant I as services/runtime/ingress
    participant M as AgentRuntimeManager
    participant D as services/runtime/daemon.py
    participant G as GatewayService
    participant GT as GatewayTurnRunner
    participant B as BrainBridgeService

    C->>R: POST /v1/turn
    R->>CORE: open_turn_submission()
    CORE->>RT: submit_turn(payload)
    RT->>I: submit_turn_payload(payload)
    I->>M: build TurnRequest + submit_turn()
    M->>D: execute_turn()
    D->>I: runtime_turn_request_from_manager_request()
    I->>G: execute_runtime_turn()
    G->>GT: handle_message() / run()
    GT->>B: execute turn
    B-->>GT: assistant response
    GT-->>G: final Message
    G-->>I: runtime result
    D-->>M: TurnResponse
    M-->>CORE: TurnHandle result
    CORE-->>R: collect_sync_turn_payload()
    R-->>C: JSON response
This is why the v1 API response centers on a top-level
trace_id
and a
TurnResponse
, even though the gateway also writes its own per-turn
run_id
into session state.
/v1/turn/stream
SSE path
¶
sequenceDiagram
    participant C as Client
    participant H as api/server/streaming.py
    participant CORE as api/core/turn_execution.py
    participant RT as APIRuntime
    participant M as AgentRuntimeManager
    participant HANDLE as TurnHandle
    participant GSE as GatewayStreamEvent

    C->>H: POST /v1/turn/stream<br/>Accept: text/event-stream
    H->>CORE: open_turn_submission()
    CORE->>RT: submit_turn(payload)
    RT->>M: manager-backed submission
    H-->>C: event: meta
    loop while the turn is running
        HANDLE-->>GSE: status / token / tool / budget / final-message progress
        GSE-->>H: typed gateway stream event
        H-->>C: event: chunk
    end
    HANDLE-->>H: TurnResponse or error
    H-->>C: event: response or error
    H-->>C: event: done
Three practical notes:
without
Accept: text/event-stream
,
POST /v1/turn/stream
returns JSON with a collected
chunks
array
streamed
chunk
events come from manager-backed runtime execution and reflect the gateway/runtime progress surface rather than raw transport logs
current structural event kinds include status, assistant-token, tool-call start/completion, budget events, and final message events; provider-level streaming is still adapter-dependent
Continuity routing inside the gateway
¶
flowchart TD
    IN["GatewayService.run_once()"] --> NORMALIZE["Normalize inbound metadata"]
    NORMALIZE --> SESSION["Resolve session_id"]
    SESSION --> LIFE["Project thread lifecycle"]
    LIFE --> DECISION{"Routing decision"}

    DECISION -->|replay| REPLAY["Return pending outbound response<br/>if it still exists"]
    DECISION -->|resume_thread| EXEC["Execute on resolved thread"]
    DECISION -->|fork_thread| EXEC
    DECISION -->|reject| ERR["Raise routing / attach error"]

    REPLAY --> DONE["Response returned without re-running the brain"]
    EXEC --> CONTEXT["Build history + memory + retrieval context"]
    CONTEXT --> BRAIN["Run gateway -> brain path"]
    BRAIN --> PERSIST["Persist messages + lifecycle events"]
    PERSIST --> DELIVERY{"deliver response?"}
    DELIVERY -->|yes| READY["response.delivered -> settled"]
    DELIVERY -->|no| HOLD["response_ready_undelivered"]
This routing logic lives mainly in
services/gateway/turn/
. The key decision point is
GatewayTurnRunner._resolve_routing(...)
in
turn/flow.py
.
Data products of a successful turn
¶
The shared turn path writes several durable records, not just a final assistant message.
flowchart TD
    TURN["Accepted turn"]
    THREAD["thread decision event"]
    RUN["run-state timeline"]
    MSG["assistant / user messages"]
    ART["tool outputs / artifact refs"]
    MEM["memory + retrieval side effects"]
    STORE["runtime storage"]

    TURN --> THREAD --> STORE
    TURN --> RUN --> STORE
    TURN --> MSG --> STORE
    TURN --> ART --> STORE
    TURN --> MEM --> STORE
That split is what makes replay, run inspection, transcript export, and operator diagnostics all possible off the same runtime.
Direct tool API path
¶
The direct tool route is intentionally separate from the normal brain turn path.
sequenceDiagram
    participant C as Client
    participant R as api/routes/tools.py
    participant RT as APIRuntime
    participant S as SessionStore
    participant X as ToolExecutionContext
    participant REG as ToolRegistry

    C->>R: POST /v1/tools/{tool}/run
    R->>RT: resolve active runtime
    R->>S: resolve_session(channel, target, session_id)
    R->>X: build ToolExecutionContext
    R->>REG: execute_calls([ProviderToolCall], context)
    REG-->>R: ToolExecutionBatch
    R-->>C: { ok, trace_id, tool, artifact_refs }
This path is session-aware, but it does not invoke the gateway plus brain loop. It is best understood as direct runtime tool execution with API framing around it.
Good code entrypoints
¶
If you want to follow the live flow in source, start here in the public repo:
src/openminion/api/server/app.py
src/openminion/api/routes/turns.py
src/openminion/api/core/turn_execution.py
src/openminion/api/server/streaming.py
src/openminion/api/runtime.py
src/openminion/services/runtime/ingress/__init__.py
src/openminion/services/runtime/daemon.py
src/openminion/services/gateway/turn/__init__.py
src/openminion/services/brain/service.py
src/openminion/modules/brain/runner/coordinator.py
src/openminion/modules/brain/execution/entry.py
src/openminion/modules/brain/execution/dispatch.py
Read next
¶
Component Interactions
for boundary-by-boundary diagrams
Turn & Session Lifecycle
for identifiers, persistence, and resume behavior
HTTP API
for the external request contract
Repository Map
for a source-oriented reading path
