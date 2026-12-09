# Workflow Modes

Source: https://www.openminion.com/docs/concepts/workflow-modes/
Fetched: 2026-12-04

Workflow Modes
¶
This page is about the brain's workflow routes and execution strategies, not user-facing runtime entry surfaces such as the interactive CLI,
run
,
room
,
api run
, or daemon-backed commands.
If you want the surface-level command and server entrypoints, see
Runtime Surfaces
.
Route terminology
¶
OpenMinion uses the word "mode" in two different ways:
runtime surfaces
are how work enters the system
workflow routes
are how the brain chooses the top-level path once the turn is already inside the brain runtime
That distinction matters because a user may enter through bare
openminion
, a one-shot command, or an API surface while the brain still decides whether to
respond
directly or execute through the shared
act
path.
Route selection in one diagram
¶
flowchart TD
    TURN["GatewayTurnRunner -> BrainBridgeService"]
    RUNNER["BrainRunner.run(...)"]
    DECIDE["decide phase"]
    ROUTES{"decision-visible route"}
    RESP["respond"]
    RESPKIND["respond_kind<br/>answer / clarify"]
    ACT["act"]
    PROFILE["act_profile<br/>general / coding / research / orchestrate"]
    TARGET["execution_target.kind<br/>local / delegated"]
    INTERNAL["execution strategy"]
    RESULT["shared lifecycle + persistence path"]

    TURN --> RUNNER --> DECIDE --> ROUTES
    ROUTES --> RESP --> RESPKIND --> RESULT
    ROUTES --> ACT --> PROFILE --> INTERNAL --> RESULT
    ACT --> TARGET --> INTERNAL
The current decision-visible routes are:
respond
act
Route, task, cron, and delegate are different concepts
¶
Four related concepts have distinct roles in the runtime:
flowchart LR
    ROUTE["workflow route<br/>respond / act"]
    PROFILE["act_profile<br/>general / coding / research / orchestrate"]
    TARGET["execution_target<br/>local / delegated"]
    TASK["durable task lifecycle<br/>status / checkpoints / resume"]
    CRON["cron wake-up<br/>when to run again"]
    TURN["normal runtime turn re-entry"]

    ROUTE --> PROFILE
    ROUTE --> TARGET
    ROUTE --> TASK
    TASK --> CRON --> TURN --> ROUTE
the route decides how the current unit of work is orchestrated
act_profile
and
execution_target
refine the shared
act
path
the task layer tracks durable lifecycle state when work needs resume or scheduling semantics
cron wakes work back up by submitting another normal turn
That is why
delegate
is documented as an execution choice beneath
act
, not as a synonym for all background work.
Current route contract
¶
Route or field
What it is for
Current shape in the runtime
respond
Answer directly when execution adds no value
Same-turn direct response
respond_kind="clarify"
Ask for clarification when required inputs are missing
Clarification remains a
respond
outcome, not a separate top-level route
act
Execute work now through the shared act loop
Stable top-level execution route
act_profile="general"
Ordinary local execution
Default
act
behavior
act_profile="coding"
Repo-aware coding work
Specialized
act
profile
act_profile="research"
Bounded same-turn research work
Specialized
act
profile
act_profile="orchestrate"
Multi-step orchestration under the same route surface
Specialized
act
profile
execution_target.kind="delegated"
Hand work to another agent/runtime target
Delegated execution under
act
How route selection works
¶
The route-selection sequence is:
The decide phase emits a route plus structured fields.
The route catalog validates that the route exists and is decision-visible.
If the route is
act
,
bootstrap/resolve.py
resolves the internal act route.
execution/dispatch.py
selects the concrete execution strategy.
The result flows back into the shared lifecycle, persistence, and response path.
This is why newer behaviors can be added without inventing a separate runtime for each one. They usually extend the shared
act
path instead of multiplying the public route surface.
Public routes and execution strategies
¶
flowchart TD
    PUBLIC["public route surface<br/>respond / act"]
    RESOLVE["act-route resolution<br/>bootstrap/resolve.py"]
    OWNERS["execution strategies<br/>adaptive / coding / research / orchestrate / delegated"]
    TAXONOMY["public taxonomy<br/>execution/public_taxonomy.py"]
    STATUS["public status + route payload"]

    PUBLIC --> RESOLVE --> OWNERS --> TAXONOMY --> STATUS
The important practical rule is:
the public route contract is intentionally small
execution handlers can be richer and more specialized
diagnostics map those branches back to
respond
or
act
, with extra
  structured fields when needed
This keeps the user-facing mental model stable even while the internal act pipeline evolves.
Routes, phases, and statuses are different things
¶
A common source of confusion is treating every internal brain label as a top-level workflow mode.
They are not the same:
routes
are the public decision-visible choices:
respond
or
act
phases
are the governed brain steps such as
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
statuses
are runtime progress states such as
active
,
continue
,
waiting_user
,
job_pending
,
done
,
error
, and
stopped
That is why
plan
is still important in the brain, but it is no longer the public top-level route contract described to users.
Waiting and pending behavior
¶
Workflow mode does not guarantee an immediate final answer.
flowchart TD
    START["route selected"]
    EXEC["work executes"]
    CHECK{"result state"}
    WAIT["waiting_user<br/>needs clarification, confirmation, or user action"]
    JOB["job_pending<br/>scheduled follow-up work exists"]
    DONE["done"]
    ERR["error / stopped"]

    START --> EXEC --> CHECK
    CHECK --> WAIT
    CHECK --> JOB
    CHECK --> DONE
    CHECK --> ERR
Two examples from the live transition model:
clarify_requested
moves
active
work to
waiting_user
job_scheduled
moves
active
work to
job_pending
Those are normal route outcomes, not side channels.
Current public behavior
¶
For most applications:
use
respond
for direct answers and ordinary local
act
for execution
use coding, research, orchestration, and delegated execution as specialized
  strategies beneath
act
evaluate specialized strategies against your workload before relying on them
  for complex end-to-end autonomy
Delegated execution remains part of the stable
act
contract rather than a
separate top-level route.
Best files to read next
¶
For contributors, the most useful files to read are:
src/openminion/modules/brain/bootstrap/route_catalog.py
src/openminion/modules/brain/bootstrap/resolve.py
src/openminion/modules/brain/schemas/decisions.py
src/openminion/modules/brain/execution/entry.py
src/openminion/modules/brain/execution/dispatch.py
src/openminion/modules/brain/execution/public_taxonomy.py
src/openminion/modules/brain/runner/coordinator.py
src/openminion/modules/brain/loop/
Related pages
¶
Runtime Surfaces
Design Overview
Execution Flow
Development Status
