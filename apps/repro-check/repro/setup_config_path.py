"""Show where `openminion setup --provider ... --no-chat` writes agents.json.

Runs the command in an empty temporary directory with a placeholder key. The
command makes no provider request ("Connection not tested"). Prints whether
the file appeared under the current directory or under the home directory.

Usage: python repro/setup_config_path.py
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile


def main() -> int:
    exe = shutil.which("openminion") or str(pathlib.Path(sys.executable).with_name("openminion.exe"))
    work = pathlib.Path(tempfile.mkdtemp(prefix="omsetup-"))
    home_config = pathlib.Path.home() / ".openminion" / "agents.json"
    home_before = home_config.exists()
    env = dict(os.environ, GEMINI_API_KEY="stub-key-not-real", PYTHONUTF8="1")
    for name in ("OPENMINION_HOME", "OPENMINION_DATA_ROOT"):
        env.pop(name, None)
    try:
        proc = subprocess.run(
            [exe, "setup", "--provider", "gemini", "--model", "stub-model", "--no-chat"],
            cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        saved = [line for line in output.splitlines() if "Configuration saved at" in line]
        print("exit code:", proc.returncode)
        print("OPENMINION_HOME set: no; --config given: no; --home-root given: no")
        for line in saved:
            print(line.replace(str(work), "<cwd>").replace(str(pathlib.Path.home()), "~"))
        print("<cwd>/.openminion/agents.json exists:", (work / ".openminion" / "agents.json").exists())
        print("~/.openminion/agents.json existed before:", home_before, "| exists after:", home_config.exists())
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
