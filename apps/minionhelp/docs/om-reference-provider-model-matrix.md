# Provider & Model Matrix

Source: https://www.openminion.com/docs/reference/provider-model-matrix/
Fetched: 2026-12-04

Provider & Model Matrix
¶
OpenMinion keeps provider selection behind one config and runtime boundary.
Providers still differ in credentials, transport, model availability,
streaming behavior, and tool support. Use this page to choose a starting point,
then validate the exact deployment you plan to run.
The defaults below were checked on
2026-12-03
against the
0.1.25
release and
openminion setup --list-providers
.
These pages and source links provide additional detail:
base/config/providers.py
for built-in defaults
modules/llm/providers/
for adapters
modules/brain/diagnostics/matrix.py
for model-capability profiles
This is not a live availability board. A provider can be implemented and tested
in source while still requiring credentials, funding, a local model, or a
reachable deployment.
Primary setup presets
¶
Provider
Setup ID
Recommended model
Current posture
Echo
built-in demo path
echo
Deterministic bring-up and smoke provider; no external model
OpenAI
openai
gpt-4.1-mini
Hosted native OpenAI API
Anthropic
anthropic
claude-sonnet-5
Hosted Anthropic Messages API
OpenRouter
openrouter
openai/gpt-4.1-mini
Hosted OpenAI-compatible model routing
Cerebras
cerebras
gpt-oss-120b
Hosted OpenAI-compatible API
Groq
groq
llama-3.3-70b-versatile
Hosted OpenAI-compatible API
Ollama
ollama
llama3.1
Local adapter; the selected model must exist in Ollama
Cortensor Portal
cortensor-portal
oss-20b
Experimental hosted path; verify current availability before use
Cortensor Router
cortensor-router
gpt-oss-20b
Advanced direct Router completions path
Additional compatible presets
¶
These presets use the shared OpenAI-compatible adapter with provider-specific
credentials, endpoints, and recommended models.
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
,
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
For another compatible endpoint, use
custom-openai-compatible
or
custom-anthropic-compatible
and provide the base URL and model explicitly.
How to interpret model coverage
¶
OpenMinion includes capability profiles for
additional model families, including GPT, Claude, Gemini, Gemma, GLM, Kimi,
MiniMax, Qwen, and provider-compatible routes. A listed profile means the
runtime recognizes that model family; it does
not
guarantee availability
through every provider or confirm a recent credentialed live run.
OpenRouter accepts provider-qualified model IDs, so its usable catalog can move
faster than this repository. Treat the model ID configured for your account as
deployment data, then validate it with the actual runtime and credentials you
plan to use.
Cortensor paths
¶
The experimental hosted Portal preset recommends
oss-20b
; verify service
availability before relying on it. The direct Router preset recommends
gpt-oss-20b
and uses the completions-oriented transport.
Cortensor is documented here as an open-model backend. Do not substitute a
hosted OpenAI model name unless your Cortensor deployment explicitly exposes
that route.
Choosing a provider
¶
Need
Practical starting point
Deterministic setup without secrets
Echo
Mainstream hosted baseline
OpenAI or Anthropic
Broad hosted model routing
OpenRouter
Local model execution
Ollama
Existing named hosted service
Use its guided compatible preset
Cortensor deployment
Portal only for experimental hosted work; Router for advanced direct access
After choosing a provider:
configure its credentials or local endpoint
run
openminion doctor
run one bounded
openminion run
request
inspect the resolved runtime with
openminion status capabilities
Related pages
¶
Providers
Configuration
Environment Variables
Development Status
