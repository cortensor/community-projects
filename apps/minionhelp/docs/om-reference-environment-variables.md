# Environment Variables

Source: https://www.openminion.com/docs/reference/environment-variables/
Fetched: 2026-12-04

Environment Variables
¶
OpenMinion uses environment variables for path resolution, provider credentials, and a few runtime/debug toggles. Process environment values override runtime-config env values, so explicit shell exports win.
Core path variables
¶
Variable
Purpose
OPENMINION_HOME
Base home root for OpenMinion state and config resolution
OPENMINION_DATA_ROOT
Centralized data root for databases, logs, and generated outputs
OPENMINION_GENERATED_ROOT
Override for generated runtime artifacts
OPENMINION_CONFIG_ROOT
Optional config-root override
OPENMINION_CONFIG_PATH
Explicit config file path override
OPENMINION_DATA_ROOT_ENFORCEMENT
Data-root enforcement mode;
soft
relaxes strict path enforcement
Identity and storage variables
¶
Variable
Purpose
OPENMINION_IDENTITY_ROOT
Override the identity-profile root
OPENMINION_IDENTITY_DB
Override the identity SQLite DB path
OPENMINION_STORAGE_BACKEND
Select the storage backend implementation
OPENMINION_STORAGE_POSTGRES_URL
Postgres connection string when using a Postgres storage backend
OPENMINION_STORAGE_POSTGRES_POOL_MIN
Minimum Postgres connection-pool size
OPENMINION_STORAGE_POSTGRES_POOL_MAX
Maximum Postgres connection-pool size
Runtime and debug toggles
¶
Variable
Purpose
OPENMINION_MODULE_STANDALONE
Toggle standalone module behavior where supported
OPENMINION_LOG_LEVEL
Global log level override
OPENMINION_TURN_TIMEOUT_SECONDS
Override turn timeout behavior
OPENMINION_TRACE_REQUESTS
Enable request tracing
OPENMINION_TRACE_REQUESTS_DIR
Directory for request trace output
OPENMINION_LLM_DEBUG
Enable LLM debug capture
OPENMINION_LLM_DEBUG_PROVIDER
Limit LLM debug capture to a provider
OPENMINION_LLM_DEBUG_DIR
Directory for LLM debug artifacts
OPENMINION_LLM_DEBUG_MAX_CHARS
Character cap for debug payload capture
OPENMINION_STRICT_PROVIDER_RESPONSE_CONTRACTS
Tighten provider response validation
OPENMINION_DISABLE_LLMCTL_BRIDGE
Disable the LLM bridge path when supported
OPENMINION_VERBOSITY
Shared verbosity for scoped non-deprecated CLI surfaces:
quiet
,
normal
, or
verbose
OPENMINION_PROGRESS
Shared progress chrome setting for scoped non-deprecated CLI surfaces:
full
,
minimal
, or
off
OPENMINION_BRAIN_MAX_A2A_CALLS
Override the bounded number of A2A calls available to one brain turn
API authentication
¶
Variable
Purpose
OPENMINION_A2A_BEARER_TOKEN
Required bearer token for the external A2A JSON-RPC boundary
Keep the A2A token outside committed configuration and send it only to the
trusted local or network endpoint you configured.
Provider credentials
¶
Variable
Purpose
OPENAI_API_KEY
OpenAI provider key
ANTHROPIC_API_KEY
Anthropic provider key
OPENROUTER_API_KEY
OpenRouter provider key
CEREBRAS_API_KEY
Cerebras provider key
GROQ_API_KEY
Groq provider key
OLLAMA_API_KEY
Ollama key when used
CORTENSOR_API_KEY
Cortensor provider key
MINIMAX_API_KEY
MiniMax preset key
MOONSHOT_API_KEY
Kimi / Moonshot preset key
ZAI_API_KEY
Z.ai and Z.ai Coding preset key
DEEPSEEK_API_KEY
DeepSeek preset key
DASHSCOPE_API_KEY
Qwen via DashScope preset key
GEMINI_API_KEY
Gemini compatible preset key
XAI_API_KEY
xAI preset key
MISTRAL_API_KEY
Mistral AI preset key
TOGETHER_API_KEY
Together AI preset key
OPENAI_COMPATIBLE_API_KEY
Default key for a custom OpenAI-compatible endpoint
ANTHROPIC_COMPATIBLE_API_KEY
Default key for a custom Anthropic-compatible endpoint
TAVILY_API_KEY
Tavily search tool key
BRAVE_API_KEY
Brave search tool key
GITHUB_TOKEN
Default token env var for GitHub PR/repo tools
The GitHub tool family can also be configured to read a profile-specific token env name. If no override is set, it falls back to
GITHUB_TOKEN
. Write-capable GitHub actions also require runtime grants and the repository, branch, path, base-branch, and PR-head policy gates to pass.
Tool and integration variables
¶
Variable
Purpose
GITHUB_API_BASE_URL
Override the GitHub REST API base URL for the GitHub tool family
GITHUB_TIMEOUT_SECONDS
Override per-call timeout for the GitHub tool family
OPENMINION_PLUGIN_PATHS
Ordered local roots used for plugin discovery and lifecycle commands
OPENMINION_SECURITY_SEMGREP_CONFIG
Required local Semgrep rule file or directory for
security.scan_code
OPENMINION_SECURITY_SEMGREP_EXECUTABLE
Override the Semgrep executable name or path
OPENMINION_SECURITY_TRIVY_EXECUTABLE
Override the Trivy executable name or path
OPENMINION_SECURITY_ALLOWED_ROOTS
Platform-separated roots allowed for local security scans
The built-in provider config also lets you point at custom env var names through fields such as
api_key_env
, but the variables above are the defaults.
Daytona sandbox
¶
Daytona remains disabled when
OPENMINION_DAYTONA_ENDPOINT
is absent.
Variable
Purpose
OPENMINION_DAYTONA_ENDPOINT
Enable the Daytona runner and select its API endpoint
DAYTONA_API_KEY
Default Daytona SDK credential variable
OPENMINION_DAYTONA_API_KEY
Explicit Daytona credential override
OPENMINION_DAYTONA_API_KEY_ENV
Select a different environment variable for the Daytona credential
OPENMINION_DAYTONA_IMAGE
Override the default remote workspace image
OPENMINION_DAYTONA_CONNECT_TIMEOUT_S
Connection timeout in seconds
OPENMINION_DAYTONA_COMMAND_TIMEOUT_S
Remote command timeout in seconds
OPENMINION_DAYTONA_MAX_OUTPUT_BYTES
Maximum retained remote command output
OPENMINION_DAYTONA_VERIFY_TLS
Set to
0
,
false
,
no
, or
off
to disable TLS verification; keep verification enabled for normal use
See
Production
for the minimal
operator setup and maturity boundary.
Skill-related variables
¶
Variable
Purpose
OPENMINION_DISABLE_SKILL
Disable skill commands entirely
OPENMINION_SKILL_LOCAL_FALLBACK
Allow skill import fallback to local workspace paths
These are mostly useful in development or during module bring-up.
Typical shell setup
¶
export
OPENMINION_HOME
=
"
$HOME
/.openminion-home"
export
OPENMINION_DATA_ROOT
=
"
$OPENMINION_HOME
/.openminion"
export
OPENAI_API_KEY
=
...
Then run commands normally:
openminion
config
show
openminion
run
"hello"
Practical advice
¶
Use environment variables for secrets and local-machine path differences.
Use
agents.json
for durable runtime configuration.
Prefer setting provider keys via the env var named in the provider config, rather than hardcoding secrets into config files.
Related pages
¶
Configuration
Config Model
