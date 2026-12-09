# Tool System

Source: https://www.openminion.com/docs/concepts/tool-system/
Fetched: 2026-12-04

Tool System
¶
The tool system is how OpenMinion turns a chat-style model into an agent runtime that can inspect state, read files, execute actions, and call external services.
The simplest way to think about it is:
the model sees stable tool IDs
the runtime resolves those IDs to registered implementations
policy and availability checks run before execution
tool results flow back into the turn so the agent can keep reasoning
There are two public tool stories in OpenMinion:
the model-driven path, where a normal turn decides to call a tool
the direct API path, where a client calls
/v1/tools/{tool}/run
without entering the brain loop
Model-facing tools vs runtime tool modules
¶
flowchart TD
    MODEL["Model-facing tool ID<br/>file.read / web.search / browser"]
    EXPOSURE["schema exposure + selection"]
    BINDING["binding resolution"]
    RUNTIME["runtime candidate<br/>tool module implementation"]
    RESULT["structured tool result"]

    MODEL --> EXPOSURE --> BINDING --> RUNTIME --> RESULT
OpenMinion separates the name the model sees from the module that implements it.
Examples of model-facing tool IDs:
file.read
exec.run
web.search
browser
code.repo_index
github.fetch_pr
github.post_pr_review
task.schedule
Behind those IDs, the runtime may use:
a direct tool module such as
tools/file
a provider-backed tool module such as
tools/search/providers/tavily
a compatibility layer that exposes one stable surface while different backends do the work
This distinction matters because it lets OpenMinion keep the agent contract stable while swapping implementation details underneath.
What happens during a tool call
¶
sequenceDiagram
    participant Runner as BrainRunner
    participant Exposure as tool exposure / selection
    participant Registry as ToolRegistry
    participant Policy as binding policy
    participant Runtime as tool implementation

    Runner->>Exposure: build prompt tool schemas
    Exposure-->>Runner: model-visible tool set
    Runner->>Registry: execute_calls([...])
    Registry->>Policy: resolve binding and enforce policy
    Policy-->>Registry: allowed candidate
    Registry->>Runtime: invoke tool method
    Runtime-->>Registry: content / data / error
    Registry-->>Runner: ToolExecutionBatch
OpenMinion builds the tool inventory during runtime bootstrap.
The model receives schemas for the tools that are currently available.
If the model emits a tool call, the runtime resolves the tool ID.
Arguments are validated against the tool schema.
Action policy and availability checks are applied.
The tool executes and returns structured output.
The result is appended to the ongoing turn so the brain can continue.
This happens inside the broader brain/gateway loop rather than as a totally separate subsystem.
Progressive coding-tool exposure
¶
Since
0.0.21
, coding turns can keep a bounded active schema set while showing
the model an inactive tool directory. The model requests one exact inactive
schema through
tool.request
(or the provider-safe wire name
tool_request
),
waits for activation, and then calls the activated tool. The runtime rejects
direct calls to inactive schemas.
Schema activation only selects from already requestable tools. It does not
activate an exposure profile or bypass credentials, dependency readiness,
policy, scopes, or approval. The 105 default-visible catalog IDs are therefore
not a promise that every schema appears in every model request.
Coding completion also uses explicit closure dispositions. A successful tool
call is execution evidence, not an automatic declaration that the objective is
complete.
Direct tool route vs model-driven tool call
¶
flowchart LR
    TURN["Normal model turn"]
    MODEL["model emits tool call"]
    REG1["ToolRegistry.execute_calls(...)"]
    API["POST /v1/tools/{tool}/run"]
    ROUTE["api/routes/tools.py"]
    REG2["ToolRegistry.execute_calls(...)"]
    RESULT["structured tool result"]

    TURN --> MODEL --> REG1 --> RESULT
    API --> ROUTE --> REG2 --> RESULT
Both paths use the same runtime tool registry, but only the model-driven path loops back into the ongoing brain turn.
Registration model
¶
flowchart TD
    LIFE["LifecycleService.build(...)"]
    DEFAULTS["build_default_tool_registry()"]
    HOOKS["plugins.register_tool_extensions(...)"]
    REG["ToolRegistry"]
    MANIFESTS["binding manifests + runtime candidates"]

    LIFE --> DEFAULTS --> REG
    LIFE --> HOOKS --> REG
    REG --> MANIFESTS
The current system is module-first. In practice, most tool capabilities live under
tools/<name>/
and are registered through a registrar.
A typical tool module may include:
tools/<name>/
__init__.py
plugin.py
registrar.py
provider.py        # optional
interfaces.py      # optional
constants.py       # optional
Not every module has all of these files, but the common pattern is:
plugin.py
contains runtime behavior
registrar.py
declares how the tool binds into the registry
__init__.py
exports the module registrar
This documentation uses
tool module
for the current extension model. Some
source filenames retain
plugin
for compatibility with earlier versions.
When tracing the selection logic in source, the key orchestration path now lives under
src/openminion/services/tool/selection.py
.
The source contract also has a shared display-name helper under
modules/tool/contracts/display_names.py
. User-facing surfaces can render friendly labels while preserving the raw model-facing IDs internally.
Tool families in the current runtime
¶
The current model-facing catalog includes families such as:
file operations
command execution
browser automation
web search and fetch
host metrics and structured inventory reports
bounded blockchain inspection, transaction preparation, and submission
code navigation and structured repo indexing
repository Git operations
tool-authoring and tool-inspection helpers
session-scoped planning helpers
scheduled-task and watch helpers
agent inspection and sub-agent delegation helpers
GitHub PR inspection plus policy-gated write-safe PR/repo actions
explicit memory operations
time, weather, and location helpers
Google Workspace integration
skill management
scheduled task management
profile-gated operations and infrastructure inspection
See
Tool Catalog
for the current built-in IDs.
The current runtime contracts define
166 model-facing tool IDs
under
modules/tool/contracts/model_ids.py
.
Of those,
105 are default-visible
and
61 are profile-gated
. The gated
set contains base and specialized operations tools, offline security and
reporting tools, and legacy plan compatibility tools, so a normal model context
stays focused while specialized workflows can opt in.
The profile split is intentional: default-visible tools cover common local
runtime work, while profile-gated IDs require an explicit exposure profile.
Inspect the active classification with:
openminion
tools
exposure
status
Availability and policy
¶
Not every registered tool is always callable.
Tool availability can be affected by:
the configured action policy
runtime environment readiness
provider credentials or local dependencies
explicit enable/disable rules
session-scoped grants or restrictions
That is why
openminion tools list
distinguishes between what exists and what is currently available.
Provider-backed tool modules
¶
flowchart TD
    SEARCH["web.search"]
    FETCH["web.fetch"]
    BROWSER["browser"]
    SEARCH --> TAVILY["search_tavily"]
    SEARCH --> BRAVE["other search backend"]
    FETCH --> FETCHER["fetch backend"]
    BROWSER --> PLAYWRIGHT["browser_playwright"]
Several user-visible tool families can be implemented by different backing modules. Common examples include:
search providers such as Brave or Tavily behind
web.search
browser providers behind
browser
fetch backends behind
web.fetch
GitHub provider registration behind the
github.*
PR/repo tools, with write-capable actions additionally gated by credentials, runtime grants, and write-policy allowlists
This is one of the key design choices in OpenMinion: the agent learns a stable capability surface while the runtime retains freedom to choose the implementation.
Inspecting the live registry
¶
The runtime is intentionally inspectable. Useful commands include:
openminion
tools
list
openminion
tools
list
--verbose
openminion
tools
schema
file.read
openminion
tools
run
time
--json
'{}'
openminion
status
tools
These commands report the registry loaded by your installed version and
configuration.
Design benefits
¶
This structure gives OpenMinion a few important properties:
stable model-facing tool contracts
modular provider swaps
centralized safety and policy checks
better debuggability than ad hoc function-calling wrappers
easier extension through isolated tool modules
Read next
¶
Tool Catalog
for the current model-facing inventory
Adding a Tool Module
to add a capability
Component Interactions
for the surrounding runtime boundaries
