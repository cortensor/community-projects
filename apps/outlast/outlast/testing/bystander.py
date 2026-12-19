"""A bystander: OpenMinion's read-only CLI opening a worker's A2A store from another process.

On 0.1.27 this is enough to fail every A2A job older than the stale-heartbeat limit: any
process that builds an A2ARuntime on the store runs stale-job recovery, and `a2actl agents
list` builds one.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def a2actl_agents_list(state_db: Path, stale: int, work_dir: Path | None = None) -> subprocess.CompletedProcess:
    """Run `a2actl agents list` against `state_db` with the given stale-heartbeat limit.

    OPENMINION_* variables are removed from the CLI's environment: with OPENMINION_HOME set,
    a2actl refuses a state path outside that home, and the answer must not depend on what
    the calling process happens to have exported.
    """
    work_dir = work_dir or state_db.parent
    config = work_dir / "bystander.yaml"
    config.write_text(
        "version: 1\n"
        "storage:\n"
        f"  state: {{backend: sqlite, path: {state_db}}}\n"
        f"  audit: {{backend: sqlite_rotated, root: {work_dir / 'bystander-audit'}}}\n"
        f"artifacts: {{root: {work_dir / 'bystander-art'}}}\n"
        f"recovery: {{stale_heartbeat_sec: {stale}}}\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENMINION_")}
    a2actl = str(Path(sys.executable).parent / "a2actl")
    return subprocess.run([a2actl, "--config", str(config), "agents", "list"],
                          capture_output=True, text=True, env=env)
