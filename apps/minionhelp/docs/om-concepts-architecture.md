# Architecture

Source: https://www.openminion.com/docs/concepts/architecture/
Fetched: 2026-12-04

Architecture
¶
OpenMinion is a local-first runtime that keeps one shared execution model across CLI, HTTP, daemon, tools, scheduling, and persistent session continuity. The current runtime centers on a few stable pieces:
APIRuntime
as the composition root
a runtime-ingress layer for request normalization and manager bridging
a gateway layer for continuity and lifecycle control
a brain bridge over the phase-driven
BrainRunner
a module-first tool system over durable storage
typed gateway stream events for progress and final-message updates
This page describes the current public runtime shape:
default_agent
selects the active profile, shared policy lives under
runtime.*
, and per-agent overrides live directly under
agents.<id>.*
.
It is also a wiring diagram, not a maturity claim. For the public snapshot of what is most reliable today versus what is still developing, see
Development Status
.
If you only want the shortest mental model, it is this:
surfaces submit work into
APIRuntime
runtime ingress normalizes the turn request
the gateway resolves continuity and context
the brain runtime executes the turn
storage, memory, retrieval, providers, and tools sit behind that shared flow
Current runtime stack
¶
flowchart TD
    SURFACES["Interactive CLI / HTTP API / daemon-backed commands"]
    RUNTIME["APIRuntime"]
    INGRESS["services/runtime/ingress/"]
    MANAGER["AgentRuntimeManager"]
    DAEMON["services/runtime/daemon.py"]
    GATEWAY["GatewayService"]
    TURN["GatewayTurnRunner"]
    BRIDGE["BrainBridgeService"]
    RUNNER["BrainRunner<br/>runner/coordinator.py"]
    ENTRY["brain execution entry / dispatch"]
    LLM["Provider adapters"]
    TOOLS["ToolRegistry + tool modules"]
    STREAM["GatewayStreamEvent<br/>services/gateway/streaming.py"]
    STATE["Session / memory / retrieval / storage"]

    SURFACES --> RUNTIME
    RUNTIME --> INGRESS
    RUNTIME --> MANAGER
    MANAGER --> DAEMON --> INGRESS
    INGRESS --> GATEWAY --> TURN --> BRIDGE --> RUNNER --> ENTRY
    TURN --> STATE
    ENTRY --> LLM
    ENTRY --> TOOLS
    GATEWAY --> STREAM
    TOOLS --> STATE
For the step-by-step request path, see
Execution Flow
.
Responsibilities by layer
¶
flowchart LR
    SURFACES["Surfaces<br/>interactive CLI, HTTP, daemon clients"]
    RUNTIME["Runtime container<br/>APIRuntime"]
    SERVICES["Orchestration<br/>ingress, gateway, runtime manager"]
    MODULES["Domain modules<br/>brain, llm, memory, retrieve, storage"]
    TOOLS["Concrete capabilities<br/>tool modules and provider adapters"]
    STATE["Durable state<br/>sessions, runs, memory, artifacts"]

    SURFACES --> RUNTIME --> SERVICES --> MODULES --> TOOLS
    SERVICES --> STATE
    MODULES --> STATE
    TOOLS --> STATE
This is the practical "who owns what" view:
surfaces collect input and render output
APIRuntime
composes and exposes the shared runtime
services/
coordinates workflows
modules/
owns subsystem behavior
tools/
executes concrete capabilities
state persists across the whole system instead of living only in memory
The composition root
¶
Today, the main composition root is
APIRuntime
in
src/openminion/api/runtime.py
. It loads the resolved
agents.json
, resolves
OPENMINION_HOME
and
OPENMINION_DATA_ROOT
, and wires together:
config and path resolution through
ConfigManager
SQLite-by-default or PostgreSQL runtime storage, plus durable session and
  idempotency state
lifecycle extensions, channels, and plugins
provider access through the runtime LLM handle
tool registration and selection
memory and retrieval services
gateway services
the hot runtime manager used by the v1 API and daemon-backed flows
The CLI and HTTP surfaces are intentionally thin. They mostly validate input and hand work to the same runtime rather than owning their own orchestration logic.
The practical turn boundary today is
services/runtime/ingress/
. Both
APIRuntime.run_turn()
and
APIRuntime.submit_turn()
delegate there, even
though older compatibility wrappers such as
api/turns.py
still exist.
Entry paths that matter
¶
OpenMinion has two main entry patterns for a normal turn:
direct or in-process submission through
APIRuntime.run_turn()
manager-backed submission through
APIRuntime.submit_turn()
and
AgentRuntimeManager.submit_turn()
POST /v1/turn
and
/v1/turn/stream
use the manager-backed path. Most CLI one-shot and compatibility paths use the direct
run_turn()
path. They still converge inside
services/runtime/ingress/
before the gateway and brain runtime execute.
One important exception: direct tool execution through
POST /v1/tools/{tool}/run
does not go through the brain loop. That route resolves a session and calls
ToolRegistry.execute_calls(...)
directly.
Turn execution path
¶
The important mental model is that a turn is a routed and persisted workflow, not just one model call.
A surface such as
openminion run
, bare
openminion
, or
POST /v1/turn
submits work.
The runtime ingress layer validates the request, resolves agent defaults, and either executes it directly or turns it into a manager
TurnRequest
.
On manager-backed paths,
services/runtime/daemon.py
converts the queued
TurnRequest
back into a runtime turn and re-enters the ingress layer.
The gateway resolves the session, conversation, thread, attach role, replay, and resume behavior.
History, memory context, and retrieval context are assembled.
BrainBridgeService
adapts the request into
BrainRunner.run(...)
.
The runner advances through governed phases such as
CLARIFY
,
DECIDE
,
PLAN
,
ACT
,
OBSERVE
,
VERIFY
,
REFLECT
,
IMPROVE
,
COMPACT
, and
RESPOND
.
If the decision-visible route is
act
, the execution layer resolves the internal act handler.
If the model calls tools, the tool layer validates and dispatches them.
Final output, lifecycle events, and durable records are written back to storage.
That shared path is why OpenMinion can support replay, resume, cron-triggered work, progress streaming, cancellation, and consistent persistence semantics across multiple frontends.
Services vs modules
¶
You will see both
services/
and
modules/
throughout the repo.
Area
Role
api/
HTTP server, route handlers, streaming transport, runtime entry surfaces
cli/
Command parsing and terminal UX
services/
Workflow orchestration such as gateway, runtime bootstrap, and runtime manager integration
modules/
Domain subsystems such as brain, tool, memory, storage, retrieve, llm, identity, and runtime contracts
tools/
Concrete tool modules and provider-backed tool integrations
base/
Shared config, paths, logging, channels, and utility primitives
As a rule of thumb:
services/
coordinates workflows
modules/
defines subsystem behavior and contracts
tools/
contains concrete capabilities exposed through the tool system
The runtime ingress layer
¶
services/runtime/ingress/
is where turn payloads become executable runtime requests. Its smaller owners cover request shaping, payload normalization, timeout policy, gateway calls, execution, and timing.
validating direct payloads such as
message
,
session_id
, and timeout overrides
mapping manager
TurnRequest.meta
values back into gateway-facing runtime fields
resolving agent defaults, channel defaults, and provider-specific timeout floors
applying inbound metadata and workspace-root overrides
calling
GatewayService.run_once()
for the actual continuity and execution path
If you are debugging why a field is accepted or transformed differently between
/v1/turn
and direct
run_turn()
calls, start here.
The gateway's job
¶
The gateway layer is the continuity and lifecycle boundary for turns. It is responsible for:
session, conversation, and thread resolution
replay, resume, fork, and reset behavior
attach ownership and attach conflict handling
lifecycle event emission and run-state persistence
typed progress/final-message stream events for gateway-backed surfaces
memory and retrieval context injection
optional idempotency handling when an idempotency key is supplied
If you are debugging why a response replayed, forked, or resumed the wrong thread, the gateway is the place to start.
Gateway stream events are structural runtime events, not raw provider transport logs. Current event kinds include status, assistant-token, tool-call start/completion, budget events, and final message events. Provider-level token streaming is still adapter-dependent.
The brain's job
¶
The active runtime path uses
BrainBridgeService
, which adapts the higher-level agent service interface into the module-first
BrainRunner
.
Inside the runner, work is organized as explicit phases and status transitions. The runner's lifecycle entry points are
run(...)
and
step(...)
, while execution ownership beneath those entry points lives under
modules/brain/execution/
and
modules/brain/loop/
.
A few implementation details matter:
the canonical runner owner is
modules/brain/runner/coordinator.py
modules/brain/runner/__init__.py
re-exports the runner, and
StateMachineRunner
remains an alias of
BrainRunner
in
runner/coordinator.py
the current decision-visible routes are
respond
and
act
deeper execution strategy is carried by structured fields such as
respond_kind
,
act_profile
, and
execution_target
normal runtime outcomes include
waiting_user
and
job_pending
, not only immediate
done
typed recovery helpers under
modules/brain/runtime/recovery/
now own recent validation/recovery shapes instead of leaving every caller to infer repair intent
Alongside that brain path,
modules/task/runtime/lifecycle.py
manages durable
task state while cron wake-ups re-enter the normal turn path through
services/runtime/cron/executor.py
. Route logic stays in the brain, durable
lifecycle stays in the task module, and wake-up timing stays in cron/runtime
services.
For the route contract itself, see
Workflow Modes
.
Tools are module-first
¶
OpenMinion still has some historical "plugin" language, but the active tool system is module-first:
model-facing tool IDs are stable names such as
file.read
,
web.search
,
browser
,
memory.write
, and
task.schedule
runtime implementations live under
tools/*
registrars and manifests map model-facing IDs to runtime candidates
policy, availability, and selection happen before execution
Some tool modules are directly model-facing. Others are provider-specific backends behind a shared tool family.
Storage and persistence
¶
OpenMinion keeps useful runtime state on disk instead of treating each turn as a stateless prompt. The default SQLite path resolves under the data root, typically:
<OPENMINION_DATA_ROOT>/state/openminion.db
Persistent state includes:
sessions, conversations, threads, and messages
run metadata and lifecycle events
memory records and retrieval state
cron jobs and scheduled task history
operator and runtime-manager state
This local-first posture is one of the main differences between OpenMinion and a thin wrapper over a hosted LLM API.
Source layout to learn first
¶
If you are reading the code for the first time, these are the best places to start in the public repo:
src/openminion/cli/main.py
src/openminion/cli/parser/base.py
src/openminion/api/runtime.py
src/openminion/api/core/turn_execution.py
src/openminion/services/runtime/ingress/__init__.py
src/openminion/services/runtime/daemon.py
src/openminion/services/gateway/service.py
src/openminion/services/gateway/turn/__init__.py
src/openminion/services/brain/service.py
src/openminion/modules/brain/runner/coordinator.py
src/openminion/modules/brain/execution/entry.py
src/openminion/modules/brain/execution/dispatch.py
A note on legacy entrypoints
¶
Some names in the repo still reflect earlier layouts or compatibility layers. When in doubt:
trust
APIRuntime
as the current composition root
trust
services/runtime/ingress/
as the current turn-entry translation layer
trust
agents.json
and the dataclass config model
trust the gateway plus brain bridge path for live turn handling
treat
StateMachineRunner
naming in older docs or imports as compatibility language around the current
BrainRunner
owner
Read next
¶
Execution Flow
follows a real request through these owners.
Component Interactions
shows the main service and module boundaries as diagrams.
Repository Map
turns the architecture into a source-reading guide.
