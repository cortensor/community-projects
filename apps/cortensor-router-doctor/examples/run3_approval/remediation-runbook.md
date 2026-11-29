## Remediation Runbook

### Config Fixes
- For `providers.cortensor`, ensure `api_key` is set to an environment variable, e.g., `CORTENSOR_API_KEY`.
- Set `base_url` to the correct path: `http://127.0.0.1:8080/api/v2/completions` or `https://api.cortensor.app/v1`.
- Increase `timeout_seconds` to at least 360 seconds.
- Ensure `result_wait_attempts` is set to 3 or more, with `result_wait_interval_seconds` set to at least 2.0.
- Populate `dedicated_session_ids` or change `session_pool` to `auto`.
- Remove `permission_mode` from `agents.cortensor-node-ops` and use `action_policy` or runtime to request permissions.

### Gateway Timeout Adjustments
- Increase `api_turn_timeout_seconds` to at least 180-420 seconds when routing through Cortensor.

### Logs
- Address `session_pool_exhausted` errors by ensuring sessions are available in the dedicated pool.
- Handle `precommit_timeout` by increasing `precommit_timeout_seconds` and `transport_timeout_buffer_seconds` appropriately.
- Manage `http_5xx` errors by improving network stability or retries.
- Handle `auth_error` by ensuring the API key is valid and accessible.
- Handle `tool_policy_denied` errors by reviewing the action policy and potential overrides.
