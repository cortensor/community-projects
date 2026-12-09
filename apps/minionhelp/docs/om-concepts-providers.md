# Providers

Source: https://www.openminion.com/docs/concepts/providers/
Fetched: 2026-12-04

Providers
¶
OpenMinion separates agent behavior from model-provider configuration. That means you can keep the same agent and tool setup while switching between hosted APIs, local models, or a test provider.
In practice, changing providers changes the model backend, not the higher-level runtime concepts. Sessions, tools, gateway behavior, and persistence still work the same way.
This page describes the current config model. Provider selection flows
through
agents.<id>.provider
, with
default_agent
selecting the active
profile when a surface does not specify one.
Resolution flow
¶
flowchart TD
    AGENT["agents.<id>.provider"]
    BLOCK["providers.<name>"]
    HANDLE["runtime LLM handle"]
    BRIDGE["BrainBridgeService"]
    RUNNER["BrainRunner"]

    AGENT --> BLOCK --> HANDLE --> BRIDGE --> RUNNER
Two levels of configuration
¶
Provider config is split into two layers:
agents.<id>.provider
selects which provider an agent uses
providers.<name>
stores provider-specific settings such as model, base URL, and API key env name
That gives you a clean separation between "which backend should this agent use?" and "how is that backend configured?"
In multi-agent setups, each entry in
agents
can choose its own provider while
sharing the same top-level
providers
catalog and runtime services.
Guided setup presets
¶
Run
openminion setup --list-providers
for the exact list in your installed
version. The current
0.1.25
release includes these first-screen presets:
Provider
Setup ID
Recommended model
OpenAI
openai
gpt-4.1-mini
Anthropic
anthropic
claude-sonnet-5
OpenRouter
openrouter
openai/gpt-4.1-mini
Ollama
ollama
llama3.1
MiniMax
minimax
MiniMax-M3.1-Flash
Additional and experimental providers are available under
More providers or a custom endpoint
. This includes Cerebras, Groq,
Cortensor Portal, and Cortensor Router. Portal remains experimental while its
hosted service is slow or unavailable. Choose another configured provider when
you need a reliable hosted baseline.
OpenAI-compatible presets cover additional hosted services without changing
the higher-level runtime model:
Provider
Setup ID
Recommended model
MiniMax
minimax
MiniMax-M3.1-Flash
Kimi / Moonshot AI
kimi
kimi-k2.6
Z.ai
zai
glm-5.2
Z.ai Coding
zai-coding
glm-5.2
DeepSeek
deepseek
deepseek-v4-flash
or
deepseek-v4-pro
Qwen via DashScope
qwen-dashscope
qwen3.7-plus
Gemini
gemini
gemini-3.6-flash
xAI
xai
grok-4.5
Mistral AI
mistral
mistral-large-latest
Together AI
together
MiniMaxAI/MiniMax-M2.7
Use
custom-openai-compatible
or
custom-anthropic-compatible
with an
explicit base URL and model for another compatible endpoint. Recommended
models are setup defaults, not guarantees that a model is enabled for your
account.
The
echo
provider remains the credential-free bring-up path through
openminion --demo
or
openminion config init --provider echo
.
Basic configuration pattern
¶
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
If you define multiple named agents, each agent can point at a different provider while still sharing the same runtime and storage.
Common provider examples
¶
OpenAI
¶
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
Anthropic
¶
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
"anthropic"
}
},
"providers"
:
{
"anthropic"
:
{
"model"
:
"claude-sonnet-5"
,
"api_key_env"
:
"ANTHROPIC_API_KEY"
}
}
}
The CLI bootstrap accepts
claude
as a friendly init choice, but the config model is centered on the
anthropic
provider block.
Ollama
¶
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
"ollama"
}
},
"providers"
:
{
"ollama"
:
{
"model"
:
"llama3.1"
,
"base_url"
:
"http://127.0.0.1:11434"
}
}
}
Ollama is useful when you want local-first inference with the same agent/runtime stack.
Cortensor
¶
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
"cortensor"
}
},
"providers"
:
{
"cortensor"
:
{
"model"
:
"gpt-oss-20b"
,
"api_mode"
:
"cortensor_completion"
,
"base_url"
:
"http://127.0.0.1:8080/api/v2/completions"
,
"api_key_env"
:
"CORTENSOR_API_KEY"
}
}
}
The Cortensor defaults are tuned for the completion-style backend used by the current runtime. If you do not set
model
, the config/runtime path now falls back to
gpt-oss-20b
.
Echo
¶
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
"echo"
}
}
}
Echo is useful for:
initial bring-up
config testing
tool and session-path debugging
smoke tests that should not call an external model
How provider loading works
¶
sequenceDiagram
    participant Config as resolved config
    participant Runtime as APIRuntime
    participant Factory as build_runtime_llm_handle(...)
    participant Bridge as BrainBridgeService
    participant Provider as selected provider adapter

    Config->>Runtime: resolve default agent
    Runtime->>Factory: build handle for agents.<id>.provider
    Factory-->>Runtime: name + model + tool_call_strategy
    Runtime->>Bridge: construct agent runtime service
    Bridge->>Provider: generate(...)
At runtime, OpenMinion resolves the active agent, reads
agents.<id>.provider
, and then hydrates the matching provider settings from
the
providers
block. The LLM layer adapts that into the runtime bridge used
by the brain.
This matters because provider changes do not require rewriting:
tool registration
memory behavior
session persistence
API routes
gateway orchestration
Choosing a provider
¶
Here is a practical way to think about the built-ins:
echo
for testing the stack without model cost
openai
or
anthropic
for a mainstream hosted baseline
openrouter
when you want a gateway in front of multiple model families
a named compatible preset when you already use MiniMax, Kimi, Z.ai,
  DeepSeek, Qwen, Gemini, xAI, Mistral, or Together
groq
or
cerebras
when their hosted execution profile fits your workload
ollama
for local deployment
cortensor-portal
for experimental hosted Portal work when the service is
  available, or
cortensor-router
for an advanced direct Router connection
What does not change when you switch providers
¶
Changing providers does not change the higher-level OpenMinion concepts:
the agent still runs through the same gateway
tools are exposed the same way
sessions, threads, and runs are persisted the same way
turn lifecycle and tool behavior remain consistent
That separation is deliberate. Provider choice is one dimension of runtime behavior, not the whole architecture.
For the surrounding runtime diagrams, see
Architecture
and
Component Interactions
.
For current defaults, example models, and provider coverage, see
Provider & Model Matrix
.
Next step
¶
If you want to add a new backend instead of configuring an existing one, continue to
Adding a Provider
.
