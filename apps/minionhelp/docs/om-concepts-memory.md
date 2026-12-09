# Memory & Sessions

Source: https://www.openminion.com/docs/concepts/memory/
Fetched: 2026-12-04

Memory & Sessions
¶
OpenMinion keeps continuity in more than one way. The important distinction is between short-horizon conversation state and longer-lived agent memory.
The most useful way to read this page is:
transcript history explains what happened recently
memory explains what the runtime should keep carrying forward
retrieval explains what external or ingested knowledge should be pulled in for this turn
Context assembly
¶
flowchart TD
    USER["current user message"]
    HISTORY["session history window"]
    CAPSULE["memory capsule"]
    RETRIEVE["retrieval context"]
    SYSTEM["system + identity instructions"]
    CONTEXT["assembled turn context"]
    BRAIN["brain runner"]

    USER --> CONTEXT
    HISTORY --> CONTEXT
    CAPSULE --> CONTEXT
    RETRIEVE --> CONTEXT
    SYSTEM --> CONTEXT
    CONTEXT --> BRAIN
Session continuity
¶
Every turn belongs to a hierarchy of identifiers:
conversation_id
-> thread_id
-> run_id
In day-to-day usage, the human-facing handle is usually the
session
name or ID you pass on the CLI or through the API. Under the hood, OpenMinion resolves that into a conversation and thread to decide whether it should:
continue the active thread
start a fresh thread
fork from an earlier point
This is what powers
--session
,
--resume
, and
--reset-session
across the different runtime surfaces.
Session history is durable
¶
Session history is not just in-memory chat state. OpenMinion persists conversation data so it can:
resume previous work
inspect run histories
export transcripts
show lifecycle events
support daemon and API workflows without losing continuity
Because model context windows are finite, the runtime does not blindly replay the entire conversation on every turn. It reconstructs the useful context window for the current turn.
Memory is different from transcript history
¶
flowchart LR
    TRANSCRIPT["Transcript history"]
    MEMORY["Durable memory"]
    RETRIEVAL["Retrieved knowledge / skills"]

    TRANSCRIPT -->|recent messages| TURN["current turn"]
    MEMORY -->|facts + todos + session memory| TURN
    RETRIEVAL -->|semantic knowledge hits| TURN
Transcript history is the actual turn-by-turn record. Memory is a more durable abstraction over what should carry forward across sessions.
In the current runtime, memory providers can store and retrieve longer-lived context that the agent should continue to know even when the exact message history is no longer in prompt scope.
The current config model includes memory provider choices such as:
memory_v2
memory_v2_hello_world
The default runtime config uses
memory_v2
.
Retrieved knowledge and skills
¶
OpenMinion also has a retrieval path for developer-supplied content, commonly described as skills or retrievable units.
Typical examples:
runbooks
product-specific instructions
team conventions
task-specific procedures
You ingest that material ahead of time, and the runtime can retrieve relevant pieces during a turn instead of forcing everything into a giant static system prompt.
Useful commands include:
openminion
skill
ingest
--file
./SKILL.md
openminion
skill
list
openminion
skill
show
<skill-id>
openminion
skill
refresh
<skill-id>
What gets assembled before a turn
¶
sequenceDiagram
    participant Gateway as GatewayTurnRunner
    participant Sessions as SessionContextService
    participant Memory as agent_memory
    participant Retrieve as retrieve_ctl
    participant Brain as BrainBridgeService

    Gateway->>Sessions: build history window
    Sessions-->>Gateway: recent transcript
    Gateway->>Memory: build_context_with_metadata(...)
    Memory-->>Gateway: capsule text + metadata
    Gateway->>Memory: build_retrieval_context_with_metadata(...)
    Memory->>Retrieve: semantic / knowledge retrieval when enabled
    Retrieve-->>Memory: retrieve hits
    Memory-->>Gateway: retrieval text + metadata
    Gateway->>Brain: execute turn with injected context
Before the model starts responding, OpenMinion can assemble context from several places:
system and identity instructions
session transcript history
memory provider output
retrieved skill or knowledge units
current user message
That layered assembly is one of the reasons OpenMinion feels more like a runtime than a plain chatbot wrapper.
Where memory writes happen
¶
Memory is not only read before a turn. The gateway can also write back memory after the assistant responds.
sequenceDiagram
    participant Turn as GatewayTurnRunner
    participant MemoryWrite as services/gateway/memory.py
    participant AgentMemory as agent_memory adapter
    participant Cache as memory_capsule_cache
    participant Events as lifecycle events

    Turn->>MemoryWrite: record_memory_turn(...)
    MemoryWrite->>Events: memory.write.started
    MemoryWrite->>AgentMemory: record_turn(...)
    AgentMemory-->>MemoryWrite: memory patch
    MemoryWrite->>Events: memory.write.completed
    alt refresh_on_write and patch changed
        MemoryWrite->>AgentMemory: build_context(session_id, "")
        AgentMemory-->>MemoryWrite: refreshed capsule
        MemoryWrite->>Cache: update cached capsule
        MemoryWrite->>Events: memory.capsule.refreshed
    else no patch change
        MemoryWrite->>Events: memory.capsule.refresh_skipped
    end
This is why memory in OpenMinion feels durable across turns rather than only being a pre-prompt retrieval trick.
Idempotency and replay safety
¶
Each run also carries its own run-level identity. This allows the runtime to reason about retries and event histories without treating every repeated request as brand new.
That matters most when the agent can perform actions:
tool calls should not be duplicated accidentally
retries should be inspectable
run histories should remain auditable
Idempotency and replay are related but separate:
idempotency helps reuse a request outcome safely
replay helps redeliver a pending assistant response without rerunning the turn
Practical mental model
¶
If you want a simple working model, use this:
session history answers "what have we said in this conversation?"
memory answers "what should this agent keep knowing over time?"
retrieval answers "what external/project knowledge should be pulled in for this task?"
OpenMinion combines all three during turn preparation.
After the turn
¶
flowchart TD
    RESPONSE["assistant response"]
    RECORD["record_memory_turn(...)"]
    PATCH["facts / todos patch"]
    CACHE{"refresh_on_write?"}
    CAPSULE["refresh cached capsule"]
    EVENTS["memory lifecycle events"]

    RESPONSE --> RECORD --> PATCH
    PATCH --> EVENTS
    PATCH --> CACHE
    CACHE -->|yes and changed| CAPSULE --> EVENTS
    CACHE -->|no| EVENTS
Related pages
¶
Terminology
Turn Lifecycle
Component Interactions
Configuration
