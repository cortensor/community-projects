# Configuration

Source: https://www.openminion.com/docs/getting-started/configuration/
Fetched: 2026-12-04

Configuration
¶
OpenMinion uses one JSON config file, normally
~/.openminion/agents.json
.
Start with
openminion setup
; edit the file directly only when you need a
repeatable or advanced configuration.
Config map
¶
Section
Owns
default_agent
Agent selected when a command does not name one
agents.<id>
Agent identity, provider choice, prompt, channel, and per-agent overrides
providers.<name>
Model, endpoint, and credential lookup for one provider
runtime
Process mode, memory family, telemetry, tools, and shared execution policy
storage
SQLite or PostgreSQL runtime database settings
Package/module sections
Memory backend, knowledge graphs, and other optional subsystem settings
The most important boundary is simple: an agent
selects
a provider, while
the provider block explains
how to connect
to it.
Create and inspect config
¶
Recommended first-run flow:
openminion
setup
openminion
config
show
Setup keeps provider identity separate from API compatibility:
provider
is the company or model host, such as MiniMax or Anthropic
model
is the selected model id, such as
MiniMax-M2.7
API adapter
is the compatible request format used to reach the provider
For built-in providers, choose the provider and model; OpenMinion selects the
API adapter. For example, MiniMax remains the provider when it uses the
OpenAI-compatible adapter.
For a deterministic no-secret config:
openminion
config
init
--provider
echo
--force
openminion
config
show
config show
displays the resolved runtime view, including defaults. Use it
when a hand-edited file does not behave as expected.
Config location
¶
The normal path is:
~/.openminion/agents.json
For an isolated project or test environment:
export
OPENMINION_HOME
=
"
$PWD
"
export
OPENMINION_DATA_ROOT
=
"
$OPENMINION_HOME
/.openminion"
The config then resolves under
$OPENMINION_HOME/.openminion/agents.json
.
Keep these variables consistent across the CLI, API, and daemon so every
process reads the same config and state.
Minimal config
¶
The smallest useful shape selects one named agent and the deterministic echo
provider:
{
"default_agent"
:
"default"
,
"agents"
:
{
"default"
:
{
"name"
:
"default"
,
"provider"
:
"echo"
}
}
}
OpenMinion fills runtime, gateway, and storage defaults around this shape.
Configure a real provider
¶
This example switches the same agent to OpenAI:
{
"default_agent"
:
"default"
,
"agents"
:
{
"default"
:
{
"provider"
:
"openai"
}
},
"providers"
:
{
"openai"
:
{
"model"
:
"gpt-4.1-mini"
,
"api_key_env"
:
"OPENAI_API_KEY"
}
}
}
Then provide the credential through the environment:
export
OPENAI_API_KEY
=
'...'
openminion
doctor
openminion
run
"Reply with one short sentence."
Built-in provider defaults include:
Provider
Config key
Default model
OpenAI
providers.openai
gpt-4.1-mini
Anthropic
providers.anthropic
claude-sonnet-5
OpenRouter
providers.openrouter
openai/gpt-4.1-mini
Ollama
providers.ollama
llama3.1
Cerebras
providers.cerebras
gpt-oss-120b
Groq
providers.groq
llama-3.3-70b-versatile
Cortensor
providers.cortensor
gpt-oss-20b
The Cortensor fallback is
gpt-oss-20b
when its model is omitted. See
Providers
for complete examples and the
Provider & Model Matrix
for the
supported defaults and validation details.
Multiple agents
¶
Each named agent can choose a provider while sharing the same runtime and
provider catalog:
{
"default_agent"
:
"reader"
,
"agents"
:
{
"reader"
:
{
"provider"
:
"anthropic"
,
"system_prompt"
:
"You are a careful reading assistant."
},
"operator"
:
{
"provider"
:
"openrouter"
,
"system_prompt"
:
"You are a tool-using local operator."
}
}
}
Select one explicitly:
openminion
run
--agent
reader
"Summarize this file."
openminion
--agent
operator
--session
ops
With multiple agents,
default_agent
must match an
agents
key.
Runtime settings worth knowing
¶
{
"runtime"
:
{
"process_mode"
:
"daemon"
,
"daemon_auto_start"
:
true
,
"memory_enabled"
:
true
,
"memory_provider"
:
"memory_v2"
,
"telemetry_enabled"
:
false
,
"log_level"
:
"INFO"
}
}
Setting
Use it for
process_mode
Choose daemon-backed or single-process execution
daemon_auto_start
Start the local daemon when a daemon-backed request needs it
memory_enabled
Enable or disable memory behavior
memory_provider
Select the OpenMinion memory implementation family
telemetry_exporter
Configure optional OTLP trace export
log_level
Set runtime log verbosity
Lower durable-memory backend selection lives under
memory.backend
; graph
context providers live under
knowledge_graphs
. See
SophiaGraph in OpenMinion
and
PragmaGraph in OpenMinion
before
configuring those advanced sections.
SQLite remains the default runtime backend. PostgreSQL configuration and the
coordinated backup, migration, and rollback procedure are documented in the
Config Model
and
Runtime Database Upgrades
.
Practical rules
¶
Keep secrets in environment variables; use
api_key_env
instead of writing
  credentials into
agents.json
.
Use CLI flags for temporary overrides and config for durable machine-local
  behavior.
Restart the daemon after changing environment variables or runtime config.
Trust
openminion config show
for the resolved shape and
openminion doctor
for readiness.
Move a config without moving secrets
¶
Export a portable config:
openminion
config
export
--out
openminion-config.yaml
Import it through guided setup or directly:
openminion
setup
openminion
config
import
openminion-config.yaml
An import merges matching fields by default; add
--force
only when the file
should replace the existing target config. Normal exports retain provider
environment-variable names, token limits, and context budgets, but omit
credential values and authentication headers. Set the referenced environment
variables on the destination machine before running a provider check.
Before changing limits to address an early stop or an expensive run, use
Turn Budgets and Token Cost
to identify the bound
that actually stopped the turn.
Read next
¶
Config Model Reference
Environment Variables
Turn Budgets and Token Cost
Provider Recipes
Operations and Troubleshooting
