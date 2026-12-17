# Finding: `openminion setup --provider cortensor-portal` Overwrites Global `providers.openai`

- **Package / Version:** `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d7673e79846eb6714c0e7451fc4306984f`
- **Environment:** Windows 10 Pro (10.0.19045), Python 3.14.7
- **Severity:** Medium-High (silently redirects unrelated `provider="openai"` agents to Cortensor Portal)
- **Upstream Issue:** https://github.com/openminion/openminion/issues/1209
- **Duplicate Check:** Searched `openminion/openminion` issues for `cortensor-portal`, `providers.openai`, and `setup`. Closed `#566` addressed a separate config-mirroring issue.

## Summary

Running `openminion --home-root <dir> --no-interactive setup --provider cortensor-portal` writes Cortensor Portal settings directly into the global `providers.openai` block of `agents.json`:

```json
{
  "api_key_env": "CORTENSOR_API_KEY",
  "base_url": "https://api.cortensor.app/v1",
  "model": "oss-20b",
  "provider_identity": {
    "model_family": "oss",
    "service_vendor": "cortensor",
    "transport_adapter": "openai_chat",
    "wire_protocol_family": "openai_chat_completions"
  }
}
```

Any other agent configured with `provider: "openai"` in the same `agents.json` (or expecting standard OpenAI defaults) is silently routed to `https://api.cortensor.app/v1` with `model: "oss-20b"` and `CORTENSOR_API_KEY`.

## Minimal Reproduction

```powershell
$env:CORTENSOR_API_KEY = "dummy-portal-test-key"
python -m openminion --home-root .\tmp-f8 --no-interactive setup --provider cortensor-portal
Get-Content .\tmp-f8\.openminion\agents.json
```

Inspect `providers.openai`: `base_url` is `https://api.cortensor.app/v1`, `api_key_env` is `CORTENSOR_API_KEY`, and `model` is `oss-20b`.

## Expected vs Actual

- **Expected:** `cortensor-portal` setup writes its Portal endpoint, `CORTENSOR_API_KEY`, `oss-20b`, and `provider_identity` strictly into the configured agent's `model_connections` / `provider_config_overrides` block, leaving global `providers.openai` pointing to OpenAI defaults.
- **Actual:** Global `providers.openai` is overwritten. While `_apply_setup_selection` (`shared_adapter` guard in `provider_setup.py`) preserves `providers.openai` when a primary sibling uses `profile.provider == "openai"`, isolated CLI reproduction confirms it misses pre-existing siblings configured via `model_connections` (`provider: "openai"`) and silently redirects them from `https://api.openai.com/v1` (`OPENAI_API_KEY`) to `https://api.cortensor.app/v1` (`CORTENSOR_API_KEY`).

## Workaround Used in Promise Ledger

`src/promise_ledger/presets.py` writes all preset overrides strictly inside `agents.<name>.model_connections[].provider_config_overrides` and verifies in `tests/test_tools_lockdown.py::test_presets_never_overwrite_global_providers_openai` that global `providers.openai` remains untouched.
