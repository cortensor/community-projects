# Runtime Surfaces

Source: https://www.openminion.com/docs/concepts/runtime-modes/
Fetched: 2026-12-04

Runtime Surfaces
¶
OpenMinion exposes the same core runtime through a few different entrypoints. The difference is mostly about how you submit turns and how long the process stays alive.
This page is about those entry surfaces. For the brain's internal workflow
routes such as
respond
and
act
, see
Workflow Modes
.
The key distinction is not only interactive versus non-interactive. It is also:
direct runtime execution through
run_turn(...)
manager-backed execution through
submit_turn(...)
Two meanings of "mode"
¶
OpenMinion docs now separate these two ideas:
Meaning
Examples
What it answers
Runtime surface
interactive CLI,
run
,
api run
,
daemon
How does work enter the runtime?
Workflow route
respond
,
act
Once inside the brain, should the runtime answer directly or execute through the shared act path?
If you are trying to understand user-facing commands, stay on this page. If you
are trying to understand how the brain decides to answer directly or execute
through the shared act path, go to
Workflow Modes
.
Surface map
¶
flowchart TD
    RUN["run"]
    INTERACTIVE["openminion"]
    API["api run"]
    GATEWAY["gateway run"]
    DAEMON["daemon + agent operator commands"]
    RUNTURN["APIRuntime.run_turn()"]
    SUBMIT["APIRuntime.submit_turn()"]
    INGRESS["runtime ingress"]
    MANAGER["AgentRuntimeManager"]
    EXEC["runtime/daemon.execute_turn()"]
    TURN["shared gateway + brain turn path"]

    RUN --> RUNTURN
    INTERACTIVE --> RUNTURN
    GATEWAY --> RUNTURN
    RUNTURN --> INGRESS
    API --> SUBMIT
    SUBMIT --> MANAGER
    DAEMON --> MANAGER
    MANAGER --> EXEC --> INGRESS
    INGRESS --> TURN
One-shot CLI:
run
¶
openminion
run
"summarize the latest session"
--session
demo
Use
run
when you want a single turn and then exit.
Under the hood, this path usually ends up at
APIRuntime.run_turn()
and then
services/runtime/ingress.run_turn_payload()
.
Some setups can still reach a daemon-backed path around the same runtime, so it is best to think of
run
as the simplest user-facing turn surface, not as a separate execution model.
It is a good fit for:
scripts
shell aliases
quick checks during development
automation that wants JSON or streaming output
Useful flags include:
--session
to keep continuity
--resume
to force reuse of the latest thread
--reset-session
to start fresh within the session
--stream
to use the streaming turn path
--json
for machine-readable output
Interactive CLI:
openminion
¶
openminion
openminion
--session
docs-work
Use bare
openminion
when you want an interactive conversation with the same
runtime and persistence model as
run
. A fresh session is created unless you
provide
--session <id>
.
It is a good fit for:
exploring agent behavior
iterating on prompts
inspecting tools and continuity by hand
debugging a specific session
The interactive CLI follows the shared
--verbosity
and
--progress
contract. The former
focus
,
chat
,
tui
, and
dashboard
names are retired
and do not own separate runtimes.
HTTP server:
api run
¶
openminion
api
run
--host
127
.0.0.1
--port
18789
This starts the local HTTP server that powers programmatic integrations and future frontends.
Use it when you want:
a local backend for a UI
direct HTTP calls from another process
streamed turn handling over an API surface
access to tools, agents, cron, and health endpoints over HTTP
The key point is that the API is not a separate product. It is another skin over the same runtime container and turn flow.
sequenceDiagram
    participant Client as external client
    participant API as api/server/app.py
    participant Runtime as APIRuntime
    participant Ingress as runtime/ingress.py
    participant Manager as AgentRuntimeManager
    participant Exec as runtime/daemon.py
    participant Turn as shared gateway + brain path

    Client->>API: POST /v1/turn
    API->>Runtime: submit_turn(payload)
    Runtime->>Ingress: submit_turn_payload(...)
    Ingress->>Manager: submit_turn(TurnRequest)
    Manager->>Exec: execute_turn(request)
    Exec->>Ingress: runtime request conversion
    Ingress->>Turn: gateway + brain execution
    Turn-->>API: final response
    API-->>Client: JSON or SSE
Gateway runtime:
gateway run
¶
openminion
gateway
run
--once
--message
"hello"
The gateway is the durable turn contract that sits between surfaces and agent execution. The
gateway run
command is the lowest-level user-facing way to exercise that path directly.
Use it when you care about:
explicit channel and target routing
attach/resume behavior
idempotency keys
testing the turn runner itself instead of the higher-level CLI ergonomics
Agent Client Protocol:
acp
¶
Install the optional ACP dependency and start the protocol server when an
editor or agent client needs a structured connection to the runtime:
python
-m
pip
install
"openminion[acp]"
openminion
acp
ACP is another bounded entry surface over OpenMinion. It does not create a
second session, tool, or policy model. Use
openminion acp --help
for the
installed release's transport and configuration options.
Agent execution commands
¶
OpenMinion also exposes commands centered on agent execution and operator controls.
Common ones include:
openminion agent --message ...
for a direct agent turn
openminion agent-check
for a smoke-test turn
openminion agent ls|status|spawn|stop|restart|logs|attach|inspect
for runtime operations
The direct
openminion agent --message ...
path uses the same runtime ingress flow as
run
. The operator subcommands matter more once you are running named agents or daemon-backed workflows.
Daemon-backed operation
¶
openminion
daemon
start
openminion
daemon
status
openminion
daemon
logs
The daemon keeps runtime services warm in the background. This matters for:
faster repeat turns
agent operator commands
long-lived automation or channel workloads
inspecting logs and runtime health
Many CLI flows can work without a separate long-running daemon, but daemon-backed execution becomes more valuable as you move from local experimentation into persistent operation.
sequenceDiagram
    participant User as CLI user
    participant Client as daemon-backed CLI command
    participant Server as local API / daemon server
    participant Manager as AgentRuntimeManager
    participant Exec as runtime/daemon.py
    participant Ingress as runtime/ingress.py
    participant Turn as shared gateway + brain path

    User->>Client: openminion run ...
    Client->>Server: local request
    Server->>Manager: submit_turn()
    Manager->>Exec: execute_turn(request)
    Exec->>Ingress: runtime request conversion
    Ingress->>Turn: execute turn
    Turn-->>Server: result
    Server-->>Client: response
    Client-->>User: output
Channel workloads
¶
Telegram and Slack are long-lived channel adapters, not separate agent
runtimes. Their messages enter the same control-plane and turn boundaries used
by the rest of OpenMinion.
The runtime uses a shared pairing foundation. The daemon path also supervises
channel listeners plus durable inbox and outbox
workers:
flowchart TD
    CHANNEL["Telegram or Slack"] --> LISTENER["Channel listener"]
    LISTENER --> INBOX["Durable inbox"]
    INBOX --> CHECKS["Pairing + scope + rate-limit checks"]
    CHECKS --> DISPATCH["Control-plane dispatcher"]
    DISPATCH --> OUTBOX["Durable outbox"]
    OUTBOX --> DELIVERY["Channel delivery adapter"]
The workers use bounded retries and terminal dead-letter outcomes. Shared
identity provenance distinguishes a paired OpenMinion namespace from an
isolated channel namespace. This remains an emerging operational surface.
Follow
Messaging Channels
for safe setup,
pairing, foreground, and daemon paths, or inspect channel-specific help:
openminion
channel
telegram
--help
openminion
channel
slack
--help
Inspection and support surfaces
¶
Besides turn entrypoints, OpenMinion includes commands for understanding runtime state:
openminion sessions list
openminion tools list
openminion tools schema <tool>
openminion status runs --session-id <session-id>
openminion status run-events --session-id <session-id> --run-id <run-id>
openminion doctor
openminion verify
openminion cron status
These are part of the product experience, not just developer extras. They make the runtime inspectable in a way many agent wrappers are not.
How to choose
¶
Scenario
Best starting point
Quick one-off prompt
openminion run
Interactive development
bare
openminion
App or frontend integration
api run
Editor or agent-client integration
acp
Low-level turn routing test
gateway run
Persistent/background operations
daemon
plus
agent
operator subcommands
Telegram or Slack workload
Messaging Channels
If you are unsure, start with bare
openminion
. Use
openminion run
for a
single non-interactive request, or move to
api run
when another process or UI
needs to talk to OpenMinion.
If you are debugging runtime behavior rather than just using it, the most useful mental grouping is:
bare
openminion
for interactive terminal use
openminion run
and
gateway run
for direct non-interactive requests
api run
for external clients and streaming integrations
daemon
plus
agent
operator commands for warmer, longer-lived managed operation
Read next
¶
Component Interactions
for deeper interaction diagrams
Workflow Modes
for brain-side route selection after a turn reaches the runner
CLI Commands
for exact operator entrypoints
HTTP API
for service integration
