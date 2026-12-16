# FirstBad report: openminion

Test: `firstbad_test.py`

| | |
| --- | --- |
| Answer | No tested release showed the bug (latest tested: 0.1.27). |

```
0.0.1                                              0.1.27
????????????????                 x???????????????????????
x bug   . ok   ? couldn't run   (blank) not tested
```

## Every release tested

| Release | Verdict | Reason | Seconds |
| --- | --- | --- | --- |
| 0.0.1 | cant_run | failed, but not with the reported symptom (AssertionError: setup did not write config: usage: openminion [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]) | 33.3 |
| 0.0.2 | cant_run | failed, but not with the reported symptom (AssertionError: setup did not write config: usage: openminion [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]) | 25.9 |
| 0.0.3 | cant_run | failed, but not with the reported symptom (AssertionError: setup did not write config: usage: openminion [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]) | 13.2 |
| 0.0.4 | cant_run | failed, but not with the reported symptom (AssertionError: setup did not write config: usage: openminion [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]) | 17.9 |
| 0.0.5 | cant_run | failed, but not with the reported symptom (AssertionError: setup did not write config: usage: openminion [-h] [--home-root HOME_ROOT] [--data-root DATA_ROOT]) | 19.6 |
| 0.0.6 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 51.0 |
| 0.0.7 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 44.9 |
| 0.0.8 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 53.3 |
| 0.0.9 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 53.0 |
| 0.0.10 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 52.3 |
| 0.0.11 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 57.2 |
| 0.0.12 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 55.5 |
| 0.0.13 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 55.1 |
| 0.0.14 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 58.0 |
| 0.0.15 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 49.8 |
| 0.0.16 | cant_run | TypeError: Agent.__init__() got an unexpected keyword argument 'config_path' | 53.3 |
| 0.1.4 | bug | AssertionError: Provider connection failure returned as a successful answer (run_state=completed with error message text, no exception) | 57.7 |
| 0.1.5 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 63.6 |
| 0.1.6 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 70.5 |
| 0.1.7 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 62.2 |
| 0.1.8 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 89.2 |
| 0.1.9 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 86.8 |
| 0.1.10 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 85.2 |
| 0.1.11 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 82.6 |
| 0.1.12 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 75.5 |
| 0.1.13 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 54.7 |
| 0.1.14 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 62.0 |
| 0.1.15 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 81.0 |
| 0.1.16 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 92.5 |
| 0.1.17 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 92.9 |
| 0.1.18 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 90.3 |
| 0.1.19 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 88.2 |
| 0.1.20 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 90.0 |
| 0.1.21 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 83.6 |
| 0.1.22 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 84.8 |
| 0.1.23 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 87.9 |
| 0.1.24 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 91.4 |
| 0.1.25 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 92.2 |
| 0.1.26 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 88.6 |
| 0.1.27 | cant_run | openminion.modules.llm.providers.contracts.ProviderError: PROVIDER_ERROR: The configured model provider failed before it could return a decision (openai request failed: [WinError 10061] No connection could be made because the target machine | 55.8 |

## Notes

- Stopped after 40 checks (the limit).

## Test FirstBad's agent wrote

Symptom: `Provider connection failure returned as a successful answer (run_state=completed with error message text, no exception)`. Versions of the test: 4.

```python
import subprocess, sys, os, tempfile, json

home = tempfile.mkdtemp()
os.environ["HOME"] = home
os.environ["USERPROFILE"] = home
os.environ["OPENAI_API_KEY"] = "sk-dummy"
CLOSED = "http://127.0.0.1:9/v1/"

p = subprocess.run([sys.executable, "-m", "openminion", "setup", "--no-chat", "--provider", "openai"],
                   capture_output=True, text=True, env=os.environ, cwd=home, input="\n\n\n\n", timeout=120)
cfg = os.path.join(home, ".openminion", "agents.json")
assert os.path.exists(cfg), "setup did not write config: " + p.stdout + p.stderr

with open(cfg) as f:
    data = json.load(f)


def patch(o):
    if isinstance(o, dict):
        for k, v in list(o.items()):
            if k in ("base_url", "api_base", "endpoint", "baseUrl") and isinstance(v, str):
                o[k] = CLOSED
            else:
                patch(v)
    elif isinstance(o, list):
        for i in o:
            patch(i)


def force_openai(o):
    if isinstance(o, dict):
        for k, v in list(o.items()):
            if k == "openai" and isinstance(v, dict):
                v["base_url"] = CLOSED
            force_openai(v)
        if isinstance(o.get("provider_config_overrides"), dict):
            o["provider_config_overrides"]["base_url"] = CLOSED
    elif isinstance(o, list):
        for i in o:
            force_openai(i)


patch(data)
force_openai(data)
with open(cfg, "w") as f:
    json.dump(data, f)

from openminion import Agent

r = Agent(instructions="You are a test agent.", config_path=cfg).run("hi", timeout_seconds=40)
text = getattr(r, "text", "") or ""
state = getattr(r, "run_state", None)
print("run_state=", state, "text=", repr(text))

provider_failed = "provider failed" in text or "Connection refused" in text or "request failed" in text
assert provider_failed, "provider failure not reproduced (unexpected output): %r" % (text,)
assert state != "completed", "Provider connection failure returned as a successful answer (run_state=completed with error message text, no exception)"
```

