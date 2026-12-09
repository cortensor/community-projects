# Facts

## Verified

- The project pins `openminion` 0.1.24, and the live evidence was recorded on 0.1.24
  `[VERIFIED: local file pyproject.toml]`.
- On 0.1.25 the SDK decodes a JSON string in a `submit_output` argument into an object for every
  provider except the Cortensor Portal, so a closure judgment whose `final_answer` holds a JSON
  answer fails validation and the turn stops `[VERIFIED: local file
  openminion/modules/llm/providers/bridge.py]` `[VERIFIED: local file
  openminion/modules/brain/loop/adaptive/finalization.py]`. Another builder reported it
  `[VERIFIED: https://github.com/openminion/openminion/issues/1050]`.
- `Agent` accepts `instructions`, `output_type`, `agent_id`, `model`, `tools`, `forced_tools`,
  `handoffs`, `name`, `session_id`, `config_path` and `runtime`, and `Agent.run` accepts
  `session_id`, `thread_id`, `timeout_seconds`, `approval_callback` and `cancel_event`
  `[VERIFIED: local file openminion/api/agent.py]`.
- `AgentRunResult` exposes `output`, `text`, `raw`, `run_id`, `run_state`, `session_id`, `id`,
  `metadata`, `stats` and `thread_id`
  `[VERIFIED: local file openminion/api/agent.py]`.
- `AgentOutputValidationError` is raised by `Agent._coerce_output` when the reply does not
  validate against `output_type`, and it carries the raw text and the pydantic error
  `[VERIFIED: local file
  openminion/api/agent.py]`.
- `Agent._build_payload` sends the instructions as `override_system_prompt`, the tools as
  `allowed_tools` and the pinned tools as `forced_tools`
  `[VERIFIED: local file
  openminion/api/agent.py]`.
- The `tool` decorator accepts `name`, `description`, `min_scope`, `dangerous`, `idempotent`,
  `tags` and `capabilities`, and attaches `tool_decl`, `tool_family_spec` and `tool_args_model`
  to the decorated function
  `[VERIFIED: local file openminion/tools/decorator.py]`.
- `min_scope="READ_ONLY"` classifies a tool as a read with no side effects, and the default
  action policy then runs it without confirmation
  `[VERIFIED: local file openminion/tools/decorator.py]`.
- `derive_tool_risk_spec(tool_name=..., tool=...)` classifies a tool from `min_scope`,
  `dangerous` and `idempotent`, and a `READ_ONLY` tool becomes risk class `read`, side effects
  `none`, reversibility `reversible`, `default_confirm` false
  `[VERIFIED: local file
  openminion/modules/policy/runtime/action_policy.py]`.
- `subagent(parent, ...)` builds a child agent that shares the parent's runtime, and it refuses
  a developer memory grant with `ValueError: developer subagent memory grants are not bound in v1`
  `[VERIFIED: local file
  openminion/api/handoff.py]`.
- `TurnTimeoutError` is raised by the runtime ingress when a turn exceeds its budget, and the
  message formats the budget with two decimals
  `[VERIFIED: local file
  openminion/services/runtime/ingress/execution.py]`.
- `ProviderError` is raised while the runtime is built when the selected provider has no
  credential, before any request is sent
  `[VERIFIED: local file
  openminion/modules/llm/providers/factory.py]`.
- `ConfigError` and `UnknownProfileError` are public exports of `openminion.base.config`, and
  an agent id outside the config catalog raises `UnknownProfileError`
  `[VERIFIED: local file
  openminion/base/config/base.py]`.
- The supported providers are `anthropic`, `echo`, `openrouter`, `groq`, `cerebras`, `ollama`,
  `openai`, `claude` and `cortensor`; an empty agent catalog falls back to `echo`
  `[VERIFIED: local file openminion/modules/llm/providers/factory.py]`.
- The `echo` provider always uses the model id `echo` and returns the last user message as
  plain text with an empty tool call list
  `[VERIFIED: local file
  openminion/modules/llm/providers/echo/adapter.py]`.
- `openminion setup --provider` presets include `openai`, `anthropic`, `openrouter`, `ollama`,
  `cerebras`, `groq`, `cortensor-portal`, `xai`, `mistral`, `together` and the two custom
  endpoint presets; the `ollama` preset needs no credential
  `[VERIFIED: local environment, output of openminion setup --list-providers]`.
- `openminion setup` provider presets do not include `echo`, so the offline config is written by
  this project instead of by `setup`
  `[VERIFIED: local file openminion/modules/tool/cli/setup.py]` — the
  preset list is printed by `openminion setup --provider <unsupported>`.
- The event requirements and the stated prize pool of `$1,150`
  `[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
- A local Ollama server with `qwen2.5:3b` is reachable in this environment on
  `http://127.0.0.1:11434`, it advertises the `tools` capability and it answered a tool turn
  of this project
  `[VERIFIED: local environment, output of http://127.0.0.1:11434/api/tags and of the live run
  receipt reports/runs/ISS-101-20261128T140311Z.json]`.
- The `OPENAI_API_KEY` that is present in this environment is rejected by `api.openai.com`
  with `401 invalid_api_key`, so it cannot be used for a live run
  `[VERIFIED: local environment]`.
- The `OPENAI_API_KEY` in this environment is accepted by the AgentRouter gateway at
  `https://agentrouter.org/v1` for the models `gpt-6.2-sol` and `gpt-6.2-astra`, and it is
  rejected by `api.openai.com` `[VERIFIED: local environment]`.
- The AgentRouter gateway serves the OpenAI Responses API only: `/v1/chat/completions` answers
  `400` with `模型 gpt-6.2-sol 不支持 /v1/chat/completions 接口，请改用 /v1/responses`, and
  `/v1/messages` answers `404` `[VERIFIED: local environment]`.
- The AgentRouter gateway refuses a request without a client marker with
  `401 {"type":"unauthorized_client_error","message":"unauthorized client detected, contact
  support for assistance at https://discord.gg/HgekCyHJqB"}`, and serves the same request when
  an `originator` header is added `[VERIFIED: local environment]`.
- The AgentRouter gateway rejects an object `tool_choice` with `500` and
  `json: cannot unmarshal object into Go struct field OpenAIResponsesResponse.tool_choice of
  type string` `[VERIFIED: local environment]`.
- The SDK's OpenAI provider posts to `{base_url}/chat/completions`, the OpenRouter provider to
  `{base_url}/chat/completions`, the Cortensor provider to `{base_url}/chat/completions` or
  `{base_url}/completions`, and the Anthropic provider to `{base_url}/messages`; no adapter in
  the SDK posts to `{base_url}/responses`
  `[VERIFIED: local file
  openminion/modules/llm/providers/openai/adapter.py]`.
- The SDK's brain accepts a `question_quote` on a task condition only when it is exactly the
  pending clarification question, and any other value raises `ValueError: Answer context must
  match the pending clarification question`
  `[VERIFIED: local file
  openminion/modules/brain/loop/context/task_delta.py]`.
- `Agent(output_type=...)` validates the final text after the turn and does not send the schema
  to the provider `[VERIFIED: local file
  openminion/api/agent.py]`.
- A live turn against `gpt-6.2-sol` completed through the SDK with 4 llm calls, 1 tool call
  and a validated `TriageDecision` `[VERIFIED: local file
  reports/runs/ISS-101-20261129T163407Z.json]`.
- The live probe list recorded 18 probes: 16 exercised, 0 failed, 2 skipped, 6 agent runs
  `[VERIFIED: local file reports/diagnostics-live.json]`.
- The whole issue corpus ran live: five issues, five completed runs, five validated
  decisions, one `read_issue` call per run `[VERIFIED: local file reports/runs/]`.
- `openminion doctor --check-turn` succeeds against the live provider, the smoke test
  finished in 17619 ms and the doctor summary is `ok: true` with 0 failures
  `[VERIFIED: local environment, output of openminion-triage doctor --config
  .openminion/agents-agentrouter.json --check-turn]`.

- The upstream issue tracker holds a report that the provider config cannot carry a custom
  request header, filed by this project on 2026-11-30
  `[VERIFIED: https://github.com/openminion/openminion/issues/912]`.
- The same tracker already holds the task sidecar report
  `[VERIFIED: https://github.com/openminion/openminion/issues/719]` and
  `[VERIFIED: https://github.com/openminion/openminion/issues/870]`, and the report that
  `output_type` does not advertise the schema to the provider
  `[VERIFIED: https://github.com/openminion/openminion/issues/853]`.
- No upstream adapter reads a header list from the provider config, on the releases 0.1.24 and
  0.1.25 and on the `dev` branch `[VERIFIED: local file
  openminion/modules/llm/providers/openai/adapter.py]`.
- The upstream maintainer verified that bug at `a54d854c` and invited a bounded fix proposal,
  calling it "a proposal invitation, not a contributor claim or approval" `[VERIFIED:
  https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`. Our scope
  proposal is `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7371247602]`.
- The fix pull request against `dev` received a changes-requested review on 2026-12-03 and a
  follow-up review on 2026-12-04, and it is not merged `[VERIFIED:
  https://github.com/openminion/openminion/pull/975]`.
- Hackathon #5 entries are pull requests to `cortensor/community-projects`; 61 were open on
  2026-12-09 `[VERIFIED: https://github.com/cortensor/community-projects/pulls]`.

- The judging weights are published: working functionality and useful outcome 25%, meaningful
  OpenMinion SDK usage 20%, reproducibility and demo quality 20%, building-block findings and
  improvement feedback 25%, relevance to Cortensor builder workflows 10%
  `[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
- The submission deadline is 2026-12-18, Pacific Time `[VERIFIED:
  https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.

## Assumptions

- The triage workflow, the issue corpus and the decision schema are this project's own design
  `[ASSUMPTION]`.
- The mapping in `RUBRIC.md` is our reading of the published criteria, not the judges' own
  `[ASSUMPTION]`.
- The local Ollama server belongs to this machine, not to this project, so its availability
  cannot be promised to a judge `[ASSUMPTION]`.
- The bridge in this project is the shortest honest way to run the SDK against a Responses only
  gateway; a judge may prefer a provider that speaks chat completions natively, and the probe
  list has not been run against one `[ASSUMPTION]`.

## Unknown

- Whether a live provider accepts the `forced_tools` hint and the `TriageDecision` schema
  unchanged, with no protocol bridge in between `[UNKNOWN]`.
- The behaviour of the Cortensor Portal with custom tools. The SDK ships a `cortensor-portal`
  setup preset for `https://api.cortensor.app/v1` with the key in `CORTENSOR_API_KEY`
  `[VERIFIED: local file openminion/modules/llm/setup_catalog.py]`, and the endpoint answers
  `401` without a key `[VERIFIED: local environment, 2026-12-09]`, but this project has no Portal
  key `[UNKNOWN]`.
- How a turn behaves when the task sidecar carries a `question_quote` that is the real pending
  clarification, because the bridge drops that field `[UNKNOWN]`.
