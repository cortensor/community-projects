"""FirstBad demo test: openminion#251.

The bug: when the model provider can't be reached, Agent.run() returned the
error text as a normal answer with run_state="completed" instead of raising
ProviderError. This test points the provider at a closed local port.

Protocol: exit 0 when the behaviour is correct (ProviderError is raised);
AssertionError when the bug is present. Anything else means this release
can't run the test.

Nothing leaves the machine: every proxy variable points at a closed local
port, and the API key is a dummy value.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

DEAD = "http://127.0.0.1:9"
for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
    os.environ[name] = DEAD
os.environ["NO_PROXY"] = os.environ["no_proxy"] = ""
os.environ["OPENAI_API_KEY"] = "dummy-not-a-key"

home = Path(os.environ.get("FIRSTBAD_WORKDIR") or os.getcwd()) / "om-home"
os.environ["OPENMINION_HOME"] = str(home)
os.environ["OPENMINION_DATA_ROOT"] = str(home / ".om")
subprocess.run(
    [sys.executable, "-m", "openminion", "config", "init", "--provider", "openai"],
    check=True,
    capture_output=True,
)
config = home / ".openminion" / "agents.json"
data = json.loads(config.read_text())
data["agents"]["openminion"]["provider"] = "openai"
data["providers"]["openai"].update(
    base_url="http://127.0.0.1:9/v1", api_key="dummy-not-a-key", timeout_seconds=5
)
config.write_text(json.dumps(data))

from openminion import Agent  # noqa: E402

try:
    with Agent(config_path=str(config), agent_id="openminion") as agent:
        result = agent.run("hello")
except Exception as exc:  # the correct behaviour: the failure is raised
    if type(exc).__name__ != "ProviderError":
        raise
    print(f"raised {type(exc).__name__}: {str(exc)[:120]}")
    sys.exit(0)

state = getattr(result, "run_state", None)
raise AssertionError(
    f"provider failure returned as a normal answer (run_state={state!r}, "
    f"text={str(result.text)[:80]!r})"
)
