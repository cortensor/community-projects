# MinionDoctor

**Cortensor Hackathon #5** · OpenMinion 0.1.27 · Python 3.11+

[Demo video (98 s)](docs/demo.mp4) · [Public source repository](https://github.com/mg-mg-mg/miniondoctor) · [Building Blocks Tested and What We Learned](FEEDBACK.md) · [OpenMinion SDK workflow](SDK_WORKFLOW.md)

Find out why your OpenAI-compatible provider fails inside OpenMinion — and verify the smallest fix without touching your config.

## Demo video

A 98-second walkthrough of the real captured run is in [docs/demo.mp4](docs/demo.mp4)
(the caption script is [docs/demo-script.md](docs/demo-script.md)).

## The 30-second story

My OpenAI-compatible provider worked perfectly. Until I plugged it into OpenMinion.

OpenMinion 0.1.27’s `from_base_config` carried a default temperature of 0.2 into the LLM control plane. SubQ Savant rejected the request with HTTP 400 and told us exactly why. “'temperature' must be 1.” Changing just that value to 1.0 gave us `PONG` with retry latencies of 396 ms (`diagnose`) and 255 ms (agent mode).

## What MinionDoctor does

1. Take a byte-for-byte temporary snapshot of the llmctl YAML. Validate the snapshot and show the agent, endpoint, model, credential availability and temperature.
2. Load the baseline client from that snapshot and send a small prompt. Any retry starts from the same snapshot, even if the original changes.
3. Classify the response using the SDK’s structured error details.
4. When the provider specifies one supported numeric value for `temperature` or `top_p`, edit a temporary copy and repeat the same call with a fresh client. Delete the copy when done.
5. Compare the original file’s final SHA-256 with the snapshot digest. A mismatch triggers a warning and leaves the diagnosis unresolved. Print the result and optionally write a redacted JSON report. Verification requires a successful retry with nonblank text, an unchanged original and no reported provider or model mismatch.

## Quick start

Use Python 3.11+ and OpenMinion 0.1.27. PyYAML comes with the SDK installation.

```sh
pip install -r requirements.txt
```

Run the tests offline with no key. They use a loopback HTTP server and dummy credentials.

```sh
python -m unittest discover -s tests -v
```

The following command sends a live request to Savant and may incur provider charges. Supply your own credential in the environment.

```sh
export OPENAI_COMPATIBLE_API_KEY=...
python doctor.py diagnose --config examples/llmctl.savant.yaml --json report.json
```

Use `--no-fix` to stop after diagnosis or `--quiet` for a single status line. Defaults are `--agent openminion`, `--prompt "Reply with exactly: PONG"` and `--max-output-tokens 64`. Exit code **0** means baseline success or verified remediation, **1** means unresolved, and **2** means a usage, configuration or file error.

For `--json`, choose a path separate from both input files. An existing destination must be a regular file. MinionDoctor rejects symlinks, directories, pipes and devices before probing. It writes a temporary file beside the destination, repeats the file type and input alias checks, then atomically replaces the report. An unsafe destination exits 2.

## Agent mode

Run a real turn with the OpenMinion 0.1 Python SDK’s `Agent`. The selected agent name must exist in both the llmctl YAML and an `agents.json` with a working, tool-capable model connection.

### Prepare a config

On a fresh installation, create `~/.openminion/agents.json` with the following command. Without `--home-root` or `OPENMINION_HOME`, OpenMinion 0.1.27 uses the current directory as its home root. Skip setup if you already have a working connection.

```sh
export OPENAI_COMPATIBLE_API_KEY=...            # SubQ Savant key in our example
openminion --home-root "$HOME" setup --provider custom-openai-compatible --agent openminion \
  --base-url https://api.subq.ai/v1 --model subq-savant-1.4 --no-chat
```

OpenMinion 0.1.27 lists `custom-openai-compatible` in `openminion setup --list-providers`. The preset reads `OPENAI_COMPATIBLE_API_KEY` and requires `--base-url`. We verified the flags and preset with `openminion setup --help` and `--list-providers`. The offline tests do not run setup.

### Run the agent

For an isolated home, use `openminion --home-root <dir> setup ...` with the same setup flags, then pass `--agent-config <dir>/.openminion/agents.json` below.

```sh
python doctor.py agent --agent-config ~/.openminion/agents.json \
  --config examples/llmctl.savant.yaml --agent openminion --json report.json
```

The agent receives the absolute YAML path and calls `miniondoctor_probe`, an idempotent `@tool` with `min_scope="READ_ONLY"`. The tool runs the same deterministic baseline, classification and optional retry as `diagnose`. It accepts only that path and returns the redacted JSON report. The prompt asks the agent to reply in one line. The reply can span multiple lines, and the CLI and JSON report show only the first 200 characters of the redacted reply as `reply_excerpt`. Use `--prompt` to append instructions for the agent. The probe still asks for `PONG`.

Agent mode supports only SQLite. It checks `storage.backend` and `storage.postgres_url` in `agents.json` along with the `OPENMINION_STORAGE_BACKEND` and `OPENMINION_STORAGE_POSTGRES_URL` environment overrides. MinionDoctor uses the SDK’s normalized environment for these checks, including names with surrounding whitespace. A non-SQLite backend or a configured PostgreSQL URL stops the command before the turn starts with exit code 2.

The agent runs from a temporary copy of `agents.json` with a fresh SQLite database. The copy and the initial hash use the same snapshot. MinionDoctor clears the memory and session archive paths in both `runtime` and `system.runtime` in the copy. It points `OPENMINION_HOME` and `OPENMINION_DATA_ROOT` at the temporary home and its `.openminion` directory for the turn. It clears the copied identity paths and binds `OPENMINION_IDENTITY_ROOT` and `OPENMINION_IDENTITY_DB` to the temporary identity directory and database. It temporarily removes padded aliases of all four path variables and clears the copied `self_improvement.notes_path` so notes stay beside the temporary database. After the turn it restores the previous environment, checks both original files by SHA-256 and deletes the temporary home. If the YAML changes between the tool result and the end of the turn, MinionDoctor revokes verification, marks the report `unresolved` and exits 1. Agent calls can incur additional charges. The agent model receives the path and redacted tool result, so review what you share.

The agent turn has a 240-second timeout. The CLI adds `agent_turn` to the report with SDK `run_state`, turn status, reply excerpt, session ID and tool count when available. It exits 1 if the probe is unresolved or `agent_turn.ok` is false, even when the probe status is `ok` or `remediated`. A passing turn requires `run_state=completed`, a nonblank reply and a probe report. A failed or cancelled turn, a missing state, or a timeout exits 1. If the tool never produced a report, the CLI writes no report file.

Live agent turn against SubQ Savant on 2026-12-18 (OpenMinion 0.1.27):

```console
$ python doctor.py agent --agent-config ~/.openminion/agents.json \
    --config examples/llmctl.savant.yaml --json report.json
MINIONDOCTOR 0.1.0 · OpenMinion 0.1.27
Config      examples/llmctl.savant.yaml  (sha256 cbd2e5a8fc5d)
Agent       openminion
Provider    openai · subq-savant-1.4 · https://api.subq.ai/v1
Auth        OPENAI_COMPATIBLE_API_KEY = set
Settings    temperature 0.2

BASELINE    FAIL · HTTP 400 · 92 ms
  error     PROVIDER_ERROR · openai request failed with HTTP 400: Unsupported value: 'temperature' must be 1.
  upstream  unsupported_value · param=temperature · request_id=req_proxy_mxsjy4x4_wcv98g

DIAGNOSIS
  class     parameter_constraint
  finding   temperature = 0.2, but the provider requires temperature = 1
  basis     HTTP 400 · upstream_param=temperature · "must be 1"

REMEDIATION (temporary copy)
  change    llmctl.generation_defaults.temperature: 0.2 -> 1.0
  retry     PASS · "PONG" · 255 ms
  verified  yes

Original configuration unchanged (sha256 cbd2e5a8fc5d).
Original agent config unchanged (sha256 46ea19eda1dd).

AGENT
  turn      PASS
  run_state completed
  agent     openminion
  reply     openminion: Probe of `examples/llmctl.savant.yaml` (one run, miniondoctor 0.1.0):

- **Diagnosis class:** provider parameter mismatch — `temperature` must be `1`, observed `0.2`.
- **Change:** `temper
  tool_calls 1
Report written: report.json (secrets redacted)
```

The agent-mode report from this run is in
[examples/agent-report.redacted.json](examples/agent-report.redacted.json).

## Example output

Live run against SubQ Savant on 2026-12-18 (OpenMinion 0.1.27):

```console
$ python doctor.py diagnose --config examples/llmctl.savant.yaml --json report.json
MINIONDOCTOR 0.1.0 · OpenMinion 0.1.27
Config      examples/llmctl.savant.yaml  (sha256 cbd2e5a8fc5d)
Agent       openminion
Provider    openai · subq-savant-1.4 · https://api.subq.ai/v1
Auth        OPENAI_COMPATIBLE_API_KEY = set
Settings    temperature 0.2

BASELINE    FAIL · HTTP 400 · 252 ms
  error     PROVIDER_ERROR · openai request failed with HTTP 400: Unsupported value: 'temperature' must be 1.
  upstream  unsupported_value · param=temperature · request_id=req_proxy_mxsjxea7_n3wioa

DIAGNOSIS
  class     parameter_constraint
  finding   temperature = 0.2, but the provider requires temperature = 1
  basis     HTTP 400 · upstream_param=temperature · "must be 1"

REMEDIATION (temporary copy)
  change    llmctl.generation_defaults.temperature: 0.2 -> 1.0
  retry     PASS · "PONG" · 396 ms
  verified  yes

Original configuration unchanged (sha256 cbd2e5a8fc5d).
Report written: report.json (secrets redacted)
```

The redacted JSON report from this run is in
[examples/report.redacted.json](examples/report.redacted.json).

## Where the example config comes from

```python
from pathlib import Path
from openminion.base.config.io import load_config
from openminion.modules.llm.config import from_base_config

home = Path.home()  # holds .openminion/agents.json
cfg = load_config(home / ".openminion" / "agents.json")
lc = from_base_config(base_config=cfg, home_root=home, data_root=home / ".openminion")
lc.llmctl.generation_defaults.temperature  # -> 0.2
```

This derivation applies when neither `<home_root>/llmctl.yaml` nor `<data_root>/llm/llmctl.yaml` exists, since OpenMinion loads an existing llmctl config first. The value comes from the default agent’s provider setting `providers.<provider>.temperature`, which defaults to 0.2 for OpenAI.

## Diagnosis classes

| Class | When | Auto-fixed? |
| --- | --- | --- |
| `ok` | Baseline succeeds | No |
| `auth_error` | SDK `AUTH_ERROR`, HTTP 401/403 or upstream credential error, even if the message mentions a timeout | No |
| `timeout` | Timeout code, message, HTTP 408 or 504 | No, marked retryable |
| `parameter_constraint` | Recognized parameter with one explicit numeric requirement | Only `temperature` and `top_p`, unless `--no-fix` |
| `model_not_found` | HTTP 404 or upstream not-found code | No |
| `unknown_400` | Other HTTP 400 | No |
| `provider_error` | Other failure | No |

## Scope and honesty

This probe covers the OpenAI-compatible chat-completions surface used by OpenMinion 0.1.27’s LLM module. A pass applies to this request alone and provides no provider certification. MinionDoctor changes only `temperature` and `top_p` when a single numeric requirement clearly belongs to the structured parameter. The entire message must express one requirement, such as “Unsupported value: 'temperature' must be 1.” or “Only supports 0.8.” A named requirement may start with `Unsupported value` or `Invalid value`. MinionDoctor allows one SDK HTTP error wrapper and skips messages of 512 characters or more because the SDK may have truncated them. Extra clauses, repeated requirements, conditions and values that already match the effective setting all prevent a retry. Otherwise the temporary copy also updates any non-null agent override. A `max_output_tokens` constraint is classified with `remediable: false` because the probe always passes an explicit token limit. An agent output budget must be positive when set. The report records the token limit, capped by that budget, in `config.effective_max_output_tokens` and uses it as the observed value for token constraints.

Routed llmctl configurations can redirect the request, so the CLI rejects them before probing. Base URLs must be plain HTTP(S) URLs without userinfo, query or fragment. Even an empty trailing `?` or `#` changes where the SDK appends the request path, so the CLI rejects either delimiter anywhere in the URL. Include a host, use a valid port if specified, and avoid whitespace or `@` in the path. Set `agents.<name>.default_model` or `llmctl.default_model` because the SDK ignores a provider-only model setting for this call. If either SDK response names a different provider or model, MinionDoctor records `diagnosis.warning`, withholds verification and exits 1 with status `unresolved`.

The two temperature fixtures are measured Savant evidence. Auth, timeout and unknown-400 cases are mocks. The CLI omits headers and strips credentials, queries and fragments from URL fields. It masks inline keys, configured and default SDK credential variables, and `runtime.env` entries whose names match a configured credential variable or contain `KEY`, `TOKEN`, `SECRET`, `PASSWORD` or `CREDENTIAL` (case-insensitive). For credential availability, MinionDoctor uses the SDK’s normalized lookup. In OpenMinion 0.1.27, process values take precedence over agent `runtime.env`, and the last matching normalized name within a source wins, even if its value is blank. Redaction covers all matching credential values, including those from padded process names. Values shorter than eight characters after trimming are excluded from masking. The report preserves the diagnostic status and configuration SHA-256. Review reports before sharing because provider messages and up to 200 characters of model output can contain other sensitive text.

## The OpenMinion SDK workflow

- `openminion.modules.llm.config.load_config(path)` validates the YAML.
- `LLMCTL.from_config(path).client(agent_name)` selects the agent.
- `client.complete(messages, max_output_tokens=64)` returns an `LLMResponse`.
- A retry rebuilds the client from `llmctl.fixed.yaml` and repeats the call.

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

## Repository layout

- `doctor.py` and `requirements.txt` contain the CLI and SDK pin.
- `examples/` contains the Savant YAML, the redacted diagnose report (`report.redacted.json`) and the live agent-mode report (`agent-report.redacted.json`).
- `docs/evidence/` holds the sanitized trace summary (`agent-trace-summary.json`) and the measured provider-check call (`provider-check-call.json`).
- `tests/test_doctor.py` runs the offline suite against `tests/fixtures/`.
- [FEEDBACK.md](FEEDBACK.md) records the SDK findings for Cortensor Hackathon #5.
- [Demo video](docs/demo.mp4) is the 98-second walkthrough; [Demo script](docs/demo-script.md) has the captions.

## License

[MIT](LICENSE) © 2026 Min Gyun Chae
