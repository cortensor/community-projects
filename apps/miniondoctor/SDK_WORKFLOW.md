# OpenMinion SDK workflow

MinionDoctor uses the OpenMinion 0.1.27 Python SDK directly; it does not reimplement the provider call.

1. **Configuration.** `openminion.modules.llm.config.load_config(path)` validates the llmctl YAML. MinionDoctor also takes a byte-for-byte snapshot of the file and reports agent, endpoint, model, credential availability and generation defaults.
2. **Baseline call.** `LLMCTL.from_config(path).client(agent_name).complete(messages, max_output_tokens=64)` sends a small prompt through OpenMinion's LLM control plane.
3. **Classification.** The SDK returns a failed `LLMResponse` whose `error.code` is `PROVIDER_ERROR` and whose `error.details` carries `status_code`, `upstream_code`, `upstream_param`, `upstream_message`, `upstream_type` and `request_id`. MinionDoctor classifies `parameter_constraint`, `auth_error`, `timeout`, `model_not_found`, `unknown_400` or `provider_error` from these fields. A numeric requirement is accepted only from anchored error templates with the structured parameter as the grammatical subject.
4. **Verified retry.** When the provider states one allowed numeric value for `temperature` or `top_p`, MinionDoctor edits a temporary copy of the YAML, repeats the same SDK call with a fresh client, verifies the retry, deletes the copy and checks that the original file's SHA-256 is unchanged.
5. **Agent mode.** `doctor.py agent` exposes the same probe as `miniondoctor_probe` (`@tool(min_scope="READ_ONLY")`) and runs it inside a real `openminion.Agent` turn. The report records the SDK `run_state`, reply excerpt and tool count.
6. **Report.** A redacted JSON report (no headers, credentials, URL userinfo or queries) is written on request.
