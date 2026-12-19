import subprocess
import sys
import tempfile
import os

# Prepare environment and command
with tempfile.TemporaryDirectory() as tmpdir:
    env = os.environ.copy()
    env["HOME"] = tmpdir
    env["XDG_CONFIG_HOME"] = os.path.join(tmpdir, ".config")
    cmd = [sys.executable, "-m", "openminion", "replay"]

    # Run the command
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)

    # Check if it crashed with AttributeError
    rc = proc.returncode
    stdout = proc.stdout
    stderr = proc.stderr

    bug_present = (rc == 1 and stdout == "" and "AttributeError" in stderr)

    if bug_present:
        print(f"BUG: exit code={rc}, stdout='{stdout}', stderr='{stderr.splitlines()[-1]}'")
        sys.exit(1)
    else:
        print(f"FIXED: exit code={rc}, stdout starts with: {stdout[:20]!r}")
        sys.exit(0)
