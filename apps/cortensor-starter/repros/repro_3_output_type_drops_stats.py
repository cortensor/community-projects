"""Repro 3: when `output_type` validation fails, the run's stats and ids are lost.

`Agent(output_type=Model)` validates the reply after the run. If it does not
validate, `AgentOutputValidationError` carries `raw_text` but no `stats`,
`metadata` or `run_id`, so a caller cannot record what the failed run cost or
which run it was. The echo provider never returns JSON, so it always fails.

Run: uv run python repros/repro_3_output_type_drops_stats.py
Throwaway OPENMINION_HOME, echo provider, no network. Exit code 0 means it reproduced.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel


class Verdict(BaseModel):
    known: bool


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENMINION_")}
        env["OPENMINION_HOME"] = str(home)
        subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"], env=env, check=True, capture_output=True)
        os.environ["OPENMINION_HOME"] = str(home)
        os.environ["OPENMINION_LOG_LEVEL"] = "ERROR"
        from openminion import Agent, AgentOutputValidationError, APIRuntime

        runtime = APIRuntime.from_config_path(str(home / ".openminion" / "agents.json"))
        try:
            plain = Agent(runtime=runtime).run("Is this a known issue?")
            print("same run without output_type: stats =", plain.stats, "run_id =", plain.run_id)
            try:
                Agent(runtime=runtime, output_type=Verdict).run("Is this a known issue?")
                print("validated (unexpected for echo)")
                return 1
            except AgentOutputValidationError as exc:
                fields = sorted(k for k in vars(exc) if not k.startswith("_"))
                print("AgentOutputValidationError fields:", fields)
                lost = [name for name in ("stats", "metadata", "run_id", "result") if not hasattr(exc, name)]
                print("missing:", lost)
        finally:
            runtime.close()
    reproduced = bool(lost)
    print("RESULT:", "reproduced" if reproduced else "not reproduced")
    return 0 if reproduced else 1


if __name__ == "__main__":
    sys.exit(main())
