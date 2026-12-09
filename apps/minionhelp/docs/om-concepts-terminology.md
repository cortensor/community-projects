# Terminology

Source: https://www.openminion.com/docs/concepts/terminology/
Fetched: 2026-12-04

Terminology
¶
OpenMinion uses a few terms repeatedly across the CLI, API, runtime, and module docs. Getting these straight early makes the rest of the system much easier to understand.
One important note up front: OpenMinion uses the word
mode
in two different ways. A runtime surface such as
chat
or
api run
is not the same thing as a brain workflow route such as
respond
or
act
.
Runtime objects
¶
Term
Meaning
Agent
A named runtime profile. An agent chooses a provider, inherits defaults from the current config model, and can have its own identity, prompt, and channel defaults.
Turn
One user input to one completed assistant outcome, including any internal tool calls, retries, reflection, and persistence.
Runtime ingress
The shared translation layer in
services/runtime/ingress/
that validates payloads, maps manager requests back into runtime turns, and hands work into the gateway.
Gateway
The orchestration layer that accepts a runtime turn, resolves continuity, builds context, calls the agent runtime, and persists the result.
Brain runtime
The current normal-turn execution engine. In live runtime wiring, OpenMinion uses
BrainBridgeService
over the
BrainRunner
, with older
StateMachineRunner
naming retained in some compatibility imports.
Runtime manager
The hot-agent and queue manager used by daemon-backed execution paths.
Continuity identifiers
¶
Term
Meaning
session_id
The durable user-facing continuity handle. CLI and API flows commonly attach to a session.
conversation_id
The logical conversation key within a sessioned interaction model.
thread_id
A concrete transcript branch inside a conversation. New threads are created for replay, fork, and reset scenarios.
run_id
A single execution attempt for a turn inside the gateway and session lifecycle model. It is useful for run-state and thread diagnostics.
trace_id
The top-level correlation identifier used by the v1 API and runtime-manager submission path while a turn is executing.
attach_id
A client attachment identity used to reason about delivery, replay, writer ownership, and reconnect behavior.
Configuration and path terms
¶
Term
Meaning
OpenMinion Home
The root used to anchor config and runtime-relative behavior. In CLI usage this is usually controlled with
OPENMINION_HOME
or
--home-root
.
Data Root
The durable storage root for generated state, DBs, module storage, logs, and artifacts. Controlled with
OPENMINION_DATA_ROOT
or
--data-root
.
Config path
The primary config file path. The current runtime uses JSON and defaults to
.openminion/agents.json
under the resolved config root.
Code organization terms
¶
Term
Meaning
Module
A domain subsystem under
src/openminion/modules/
, such as
brain
,
llm
,
memory
,
session
,
tool
, or
storage
.
Service
An orchestration layer under
src/openminion/services/
that wires modules together and exposes callable runtime behavior.
Tool module
A runtime tool implementation under
src/openminion/tools/
. Tool modules can register runtime tools and, when applicable, publish model-facing manifests.
Provider-only tool module
A tool-related module that supplies a concrete backend without adding a new model-facing tool.
search_tavily
is a good example.
Hook plugin
A message-transforming plugin used on inbound or outbound agent traffic. This is different from a tool module.
Sidecar
A helper process used by some runtime features or tools.
Tool system terms
¶
Term
Meaning
Model-facing tool
The canonical tool ID exposed to the model, such as
file.read
,
web.search
,
browser
, or
task.schedule
.
Runtime tool
The concrete runtime candidate selected to satisfy a model-facing tool request.
Registrar
The object exposed as
REGISTRAR
by a tool module. It can register runtime tools and return a manifest.
Manifest
A
ToolBindingManifest
that maps model-facing tool IDs to runtime binding IDs and runtime candidates.
Runtime binding
The contract layer between the model-facing tool name and one or more runtime candidates.
Runtime surfaces
¶
Term
Meaning
run
One-shot CLI execution.
Interactive CLI
Bare
openminion
; the canonical persistent local conversation surface.
room
Shared-session collaboration helpers for creating rooms and inviting participants.
Retired interactive names
focus
,
chat
,
tui
, and
dashboard
; no longer accepted by the current runtime. Use bare
openminion
,
run
, or
status
instead.
api run
HTTP server mode for programmatic integrations.
daemon
Background process mode used for hot runtime paths and managed request execution.
Gateway run
Lower-level gateway execution path useful for debugging and integration testing.
Workflow and scheduling terms
¶
Term
Meaning
Workflow route
The brain-selected top-level execution path for the current unit of work. The current decision-visible routes are
respond
and
act
.
respond
Answer directly when execution adds no value. Clarification remains a
respond
outcome via
respond_kind="clarify"
.
act
Execute work through the shared act loop. Specialized behavior is carried by fields like
act_profile
and
execution_target
.
act_profile
Structured hint that narrows how the shared act loop behaves, such as
general
,
coding
,
research
, or
orchestrate
.
execution_target
Structured hint describing who should execute the act task, such as
local
or
delegated
.
Delegate / delegated execution
An execution choice under
act
where another agent or runtime target performs the work. It is not a generic synonym for every async or background task.
Task
A durable lifecycle wrapper around work. Tasks are where status, resume, cancellation, checkpoints, and user-visible tracking belong.
Cron job
A schedule or wake-up definition that tells OpenMinion when to enqueue work again. Cron is a trigger layer, not a second orchestration engine.
Task-backed mode
A longer-running workflow pattern where durable task state becomes part of the execution model. This is an active architecture direction, not the default public behavior for most workflow modes today.
Quick mental model
¶
User or API client
-> runtime surface (CLI / API / daemon)
-> runtime ingress
-> gateway
-> brain runtime
-> workflow route (respond / act)
-> tools / providers / memory / session persistence
-> final response + lifecycle records
Related pages
¶
Runtime Surfaces
Workflow Modes
Architecture
Turn & Session Lifecycle
Tool System
Memory & Sessions
