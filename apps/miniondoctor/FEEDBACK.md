## Building Blocks Tested

| Block | What we exercised | Result | Evidence |
| --- | --- | --- | --- |
| Provider configuration (LLM control plane) | `openminion.modules.llm.config.load_config` and `LLMCTL.from_config(llmctl.yaml)` with custom `base_url`, `api_key_env`, `model` and `provider_identity` | Worked | Measured. The SDK reached `https://api.subq.ai/v1/chat/completions`. The [SDK error](tests/fixtures/temperature-400-sdk.json) records the URL. |
| Generation defaults | `llmctl.generation_defaults.temperature: 0.2`, derived by `from_base_config` from the default `providers.openai.temperature` | Savant rejected 0.2. The retry returned `PONG` in 396 ms (`diagnose` report) and 255 ms (agent report). | Measured. [HTTP 400 body](tests/fixtures/temperature-400.json) with `unsupported_value`, `param=temperature` and “must be 1”. |
| Error propagation | Inspected a failed `LLMResponse` | Worked well. The caller can identify the rejected field without parsing the entire error string. | Measured. [PROVIDER_ERROR](tests/fixtures/temperature-400-sdk.json) carries `status_code`, `upstream_code`, `upstream_param`, `upstream_message`, `upstream_type` and `request_id` in `error.details`. |
| Agent execution (`openminion run`) | The `custom-openai-compatible` entry in `agents.json` had `provider_config_overrides.temperature: 0.2`, matching the default `providers.openai.temperature`. | A reply probe returned `PONG`. The separate [file-listing trace](docs/evidence/agent-trace-summary.json) returned `ok=true` and all seven requests omitted temperature. | The command made no explicit connection selection. The trace cannot identify which configuration layer would have supplied temperature. |
| Diagnostics | Ran `openminion doctor --check-turn --json` and independently reproduced the provider-check SDK call. | The turn check passed. The [provider-check call](docs/evidence/provider-check-call.json) failed on a working Savant configuration with HTTP 400, `unsupported_value`, `param=temperature`. | Source review shows `openminion setup --check-provider` reaches this check. The `openminion doctor` CLI registers no `--provider-check` flag in 0.1.27. |
| Runtime isolation for a safe retry | Copy only `agents.json` into a fresh home, keeping its absolute `storage.path` for the first in-process run. | The original database already held `cli-run` for `api-user`. Pointing the copy at a new database removes the ownership conflict. | [Measured error and manual reproduction](docs/evidence/copied-home-conflict.json) on OpenMinion 0.1.27. |

## What We Learned

1. **Generation defaults.** OpenAI-compatible services accept different values. Add an `openminion provider probe` step at configuration time. Send a tiny request with the configured parameters and report any constraints before the first turn.
2. **Error propagation.** Use `status_code`, `upstream_param` and `upstream_message` to name the setting in the human error. For Savant, “temperature must be 1. Edit `llmctl.generation_defaults.temperature`.”
3. **Agent execution.** Document how the runtime selects a provider or connection and which generation settings it forwards. If the agent should honor the resolved temperature, pass it through `generation_defaults` in `_runtime_llmctl_config`.
4. **Diagnostics.** For `openminion setup --check-provider`, omit `temperature` as the traced agent requests did, or honor an explicit generation default verified for the provider. Avoid hard-coded zero and unverified defaults. Savant rejected both 0 and the derived 0.2 with HTTP 400. In 0.1.27, `openminion doctor` has no `--provider-check` flag. Point users to the setup command in its help.
5. **Runtime isolation.** Resolve `storage.path` relative to the data root or document how to relocate it. A copied home can otherwise share the original state database.
6. **Structured errors.** The upstream fields let us match the parameter to its numeric requirement. We skip ambiguous messages. Keeping these fields stable would help other SDK clients offer the same guidance.

### Reproduction

Measured on 2026-12-18 with OpenMinion 0.1.27, Python 3.12, Linux and SubQ Savant (`subq-savant-1.4`, `https://api.subq.ai/v1`). The [config](examples/llmctl.savant.yaml) selects agent `openminion`. The SDK call used `client.complete([{"role": "user", "content": "Reply with exactly: PONG"}], max_output_tokens=64)`.

At 0.2 the [provider body](tests/fixtures/temperature-400.json) and [SDK error object](tests/fixtures/temperature-400-sdk.json) preserve the failure. At 1.0 the response had `ok=true`, `output_text="PONG"` and a retry latency of [396 ms in diagnose mode](examples/report.redacted.json) or [255 ms in agent mode](examples/agent-report.redacted.json). The auth, unknown-400 and timeout fixtures are constructed offline cases. The timeout fixture describes a delay and has no HTTP body.

MinionDoctor automatically retries only `temperature` and `top_p`. The explicit `max_output_tokens` argument takes precedence over YAML defaults in `modules/llm/runtime/flow.py:187–193`, so token constraints remain unresolved. The example disables SDK retries to keep the baseline to one request. The [agent implementation](doctor.py) wraps this same workflow in a read-only SDK tool. Offline tests simulate the turn and exercise the decorated tool against a local server.

### Evidence files

**Agent requests.** In OpenMinion 0.1.27, `openminion setup` creates the connection without an explicit temperature override. In the traced `agents.json`, the `agents.openminion.model_connections.custom-openai-compatible` entry carried `provider_config_overrides.temperature: 0.2`. The provider default, `providers.openai.temperature`, was also 0.2.

For the trace, load `$HOME_ROOT/.openminion/agents.json` as a Python dictionary named `cfg`. Apply these changes and save the updated JSON to that test home before running the command.

```python
connections = cfg["agents"]["openminion"]["model_connections"]
connection = connections["custom-openai-compatible"]
connection.setdefault("provider_config_overrides", {})["temperature"] = 0.2
```

The [sanitized trace](docs/evidence/agent-trace-summary.json) records this command with the home and trace directories supplied by the operator.

```sh
OPENMINION_TRACE_REQUESTS=1 OPENMINION_TRACE_REQUESTS_DIR="$TRACE_DIR" \
  openminion --home-root "$HOME_ROOT" run --runtime-source inproc --no-progress --json \
  "List the files in /workspace/repos using your file.list_dir tool, then reply with the count."
```

The turn returned `ok=true`. All seven `subq-savant-1.4` requests (reflect, entry, four act calls and judge) had `temperature_field_present: false`. The command did not explicitly select a connection. Since both configured values were 0.2, the trace shows omission but cannot establish which configuration layer would have supplied the value.

Source review provides a separate finding. In `modules/llm/providers/factory.py`, `build_runtime_llm_handle` calls `_runtime_llmctl_config`, which builds the runtime llmctl config without `generation_defaults`. The OpenAI adapter sends temperature only when `request.temperature is not None`. Both `modules/llm/providers/openai/request_compatibility.py:64` (non-streaming `complete()`) and `modules/llm/providers/openai/adapter.py:164` (streaming) apply that condition.

**Provider check.** With the Savant connection configured for `openminion` in `~/.openminion/agents.json` and its credential available, the following SDK call sends a live request.

```python
from pathlib import Path
from openminion.api.runtime import APIRuntime

home = Path.home()
app = APIRuntime.from_config_path(None, home_root=home, data_root=home / ".openminion")
app.resolve_agent_service("openminion")
resp = app.llm.client.complete(
    [{"role": "user", "content": "Reply with exactly: openminion provider check ok"}],
    max_output_tokens=128, temperature=0,
)
print(resp.ok)
```

In the [recorded response](docs/evidence/provider-check-call.json), `resp.ok` was `False`. Savant returned HTTP 400 with `unsupported_value` for temperature. We traced the CLI path by reading `cli/commands/setup.py:501–516, 669–673, 761`. It calls `run_doctor` with `provider_check=True`, which reaches `_run_provider_connection_check` in `cli/commands/doctor.py:893`. We measured the call directly and did not run the setup command.

**Copied-home isolation.** The [conflict record](docs/evidence/copied-home-conflict.json) preserves the error measured on OpenMinion 0.1.27. This manual reproduction requires an existing `cli-run` session owned by `api-user` in the original database, for example after a daemon-backed turn. The offline tests do not create that session.

1. Start with a fresh, empty `<tmp>/.openminion` directory. Copy only `~/.openminion/agents.json` into it. Keep its absolute `storage.path` pointing at the original database. Leave the original state directory and database in place.
2. Replace `<tmp>` with the absolute temporary home path and run `openminion --home-root <tmp> run --runtime-source inproc --no-progress --json "Reply with exactly: PONG"`. The in-process client uses `cli-user` and reaches the original database. Expect `ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'`.
3. Create a fresh `<tmp>/.openminion/state` directory. In the copied `agents.json`, set `storage.path` to the absolute path `<tmp>/.openminion/state/openminion.db`. The file must not exist yet. Rerun the same command. The new database has no conflicting session. MinionDoctor prepares its agent home this way.
