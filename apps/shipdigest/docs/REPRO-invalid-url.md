# Repro: every real model provider fails with `InvalidURL: Invalid port: ':1]'`

**Product:** OpenMinion Python SDK — confirmed on `0.1.24` and `0.1.25` (PyPI; 0.1.25 is the current release)
**Environment:** Linux x86-64, Python 3.12.3, clean venv
**Severity (builder impact):** total — no real model can complete a single
turn; only the `echo` provider works.

## Minimal steps

```sh
python3 -m venv .venv
.venv/bin/pip install "openminion==0.1.24"

# any real provider; ollama shown (server verified separately, see below)
.venv/bin/openminion setup --provider ollama --model qwen2.5:0.5b --no-chat
.venv/bin/openminion run "Reply with exactly: TEST" --runtime-source inproc --no-progress
```

## Actual result

```
openminion: PROVIDER_ERROR: The configured model provider failed before it
could return a decision (InvalidURL: Invalid port: ':1]').
Please retry or switch models.
```

The same failure occurs through the Python API (`Agent(...).run(...)`,
raised as `openminion.api.ProviderError` from the brain `decide` step).

## Expected result

The turn reaches the configured provider and returns a model reply (or,
for a bad credential, the provider's own auth error).

## What was ruled out (all verified, not assumed)

| Suspect | Test | Result |
| --- | --- | --- |
| Ollama server down | Direct `POST http://127.0.0.1:11434/api/chat` to Ollama 0.40.21 | Works, ~5 s reply |
| Ollama-specific bug | Re-setup with `--provider openai --model gpt-4.1-mini` (dummy key exported so setup succeeds) | Identical `':1]'` error — a 401 would have proven plumbing healthy |
| Wrong config | Inspected `.openminion/agents.json` | ollama base_url `http://127.0.0.1:11434` (the SDK's own default); gateway host `127.0.0.1:18789` |
| base_url spelling | Set provider base_url to `http://127.0.0.1:11434`, then `http://localhost:11434`, then `http://[::1]:11434` | Identical error for all three — the mangled URL is **not** the configured provider base_url |
| Proxy env | Re-ran with all `*_PROXY` variables unset | Identical error |
| Network egress | Instrumented `httpx.Client.send` / `AsyncClient.send` / `httpx.URL` in-process | No HTTP request is ever attempted; the InvalidURL is raised during URL construction inside the SDK's provider path (possibly in a worker/sidecar process the instrumentation cannot see) |
| Runtime core broken | Same project reconfigured to `--provider echo` | Full turn completes (session + memory capture persisted) |

## Hypothesis (labeled as such)

This machine resolves `localhost` IPv6-first (`::1` is the first localhost
line in `/etc/hosts`). The fragment `':1]'` is consistent with an IPv6
literal of the form `[::1]:<port>` being re-parsed by naive host:port
splitting somewhere in the provider path. We could not reach the exact
construction site from outside the package.

## Suggested maintainer direction

- Include the exact URL string in the ProviderError wrap (today the
  message names neither the URL, the provider, nor the failing stage).
- Audit host:port handling for IPv6 literals in provider/gateway/ingress
  URL construction.
- Add a provider smoke test on a host whose `localhost` resolves
  IPv6-first.
