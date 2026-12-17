"""Repro 2: a key-less Portal default agent stops every agent from starting.

`openminion setup --agent portal --provider cortensor-portal` makes `portal` the
default agent. Without CORTENSOR_API_KEY in the environment, APIRuntime then fails
to start, even for a run that names another agent (here the echo agent `offline`).

Run: uv run python repros/repro_2_keyless_default_agent.py
Uses a throwaway OPENMINION_HOME; no network. Exit code 0 means it reproduced.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def openminion(home: Path, *args: str, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENMINION_", "CORTENSOR_"))}
    env["OPENMINION_HOME"] = str(home)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "openminion", *args], env=env, capture_output=True, text=True)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        print(openminion(home, "config", "init", "--provider", "echo").returncode, "config init --provider echo")
        # Setup needs a key in the environment to run without prompts, but stores only the env var name.
        setup = openminion(
            home,
            "setup", "--no-chat", "--agent", "portal", "--provider", "cortensor-portal", "--model", "oss-20b",
            env_extra={"CORTENSOR_API_KEY": "placeholder-not-a-key"},
        )
        print(setup.returncode, "setup --agent portal --provider cortensor-portal")
        config_path = home / ".openminion" / "agents.json"
        config = json.loads(config_path.read_text())
        config["agents"]["offline"] = {"name": "offline", "provider": "echo", "default_channel": "console"}
        config_path.write_text(json.dumps(config, indent=2))
        print("default_agent:", config.get("default_agent"))

        script = (
            "import sys\n"
            "from openminion import Agent, APIRuntime\n"
            "rt = APIRuntime.from_config_path(sys.argv[1])\n"
            "print(Agent(runtime=rt, agent_id='offline').run('hello').text)\n"
            "rt.close()\n"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENMINION_", "CORTENSOR_"))}
        env["OPENMINION_HOME"] = str(home)
        env["OPENMINION_LOG_LEVEL"] = "ERROR"
        run = subprocess.run([sys.executable, "-c", script, str(config_path)], env=env, capture_output=True, text=True)
        last = (run.stderr.strip().splitlines() or ["(no stderr)"])[-1]
        print("run on agent 'offline' without CORTENSOR_API_KEY ->", "ok" if run.returncode == 0 else f"failed: {last}")

    reproduced = run.returncode != 0
    print("RESULT:", "reproduced" if reproduced else "not reproduced")
    return 0 if reproduced else 1


if __name__ == "__main__":
    sys.exit(main())
