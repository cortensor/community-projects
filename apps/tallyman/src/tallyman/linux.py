"""Second platform: run the same probe on the same published release inside WSL (Linux), from a Windows host."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PureWindowsPath

from . import releases, sandbox
from .models import Check, ProbeRun

DISTRO = os.environ.get("TALLYMAN_WSL_DISTRO", "Ubuntu-24.04")

SCRIPT = r"""
set -u
V="$1"; SRC="$2"; TIMEOUT="$3"
ENV="$HOME/.cache/tallyman/envs/om-$V"
if [ ! -f "$ENV/.ready" ]; then
  rm -rf "$ENV"; python3 -m venv "$ENV" >/dev/null 2>&1
  "$ENV/bin/pip" install -q "openminion==$V" >/dev/null 2>&1 || { echo "TALLYMAN_ENV_FAIL"; exit 3; }
  T=$(mktemp -d)
  HOME="$T" OPENMINION_HOME="$T" OPENMINION_DATA_ROOT="$T/.openminion" OPENAI_COMPATIBLE_API_KEY=placeholder-not-a-secret \
    "$ENV/bin/python" -m openminion setup --no-chat --provider custom-openai-compatible \
    --base-url http://127.0.0.1:9/v1 --model scripted-model >/dev/null 2>&1
  F=$(find "$T" -name agents.json | head -1); [ -n "$F" ] && cp "$F" "$ENV/agents.template.json"
  rm -rf "$T"; touch "$ENV/.ready"
fi
W=$(mktemp -d); cp "$SRC/probe.py" "$SRC/scripted_provider.py" "$W/"
cd "$W"
echo "TALLYMAN_INFO $("$ENV/bin/python" -c 'import openminion,platform;print(openminion.__version__+"|"+openminion.__file__+"|"+platform.python_version()+"|"+platform.platform())')"
echo "TALLYMAN_RECORD $("$ENV/bin/python" -c 'import base64,hashlib,importlib.metadata as m,pathlib
d=m.distribution("openminion");ok=n=0
for f in d.files or []:
    if not f.hash: continue
    n+=1;p=pathlib.Path(f.locate())
    if p.exists(): ok+=base64.urlsafe_b64encode(hashlib.new(f.hash.mode,p.read_bytes()).digest()).rstrip(b"=").decode()==f.hash.value
print(ok,n)')"
env -i PATH=/usr/bin:/bin HOME="$W" OPENMINION_HOME="$W" OPENMINION_DATA_ROOT="$W/.openminion" PYTHONIOENCODING=utf-8 \
  NO_PROXY=127.0.0.1,localhost TALLYMAN_PROBE=1 TALLYMAN_CONFIG_TEMPLATE="$ENV/agents.template.json" \
  timeout "$TIMEOUT" "$ENV/bin/python" probe.py
echo "TALLYMAN_EXIT $?"
rm -rf "$W"
"""


def to_wsl_path(p: Path) -> str:
    w = PureWindowsPath(p)
    return f"/mnt/{w.drive[0].lower()}{w.as_posix()[2:]}"


def run_probe(version: str, script: str, timeout: int = sandbox.DEFAULT_TIMEOUT) -> ProbeRun | None:
    if not shutil.which("wsl"):
        return None
    src = Path(tempfile.mkdtemp(prefix="tallyman-wsl-"))
    started = time.time()
    try:
        (src / "probe.py").write_text(script, encoding="utf-8", newline="\n")
        (src / "scripted_provider.py").write_text(sandbox.fixture_source(), encoding="utf-8", newline="\n")
        (src / "run.sh").write_text(SCRIPT, encoding="utf-8", newline="\n")
        r = subprocess.run(["wsl", "-d", DISTRO, "--", "bash", to_wsl_path(src / "run.sh"), version, to_wsl_path(src),
                            str(timeout)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout + 900)
        out = r.stdout
        if "TALLYMAN_ENV_FAIL" in out:
            return None
        info = next((l.split(" ", 1)[1] for l in out.splitlines() if l.startswith("TALLYMAN_INFO ")), "")
        exit_line = next((l for l in out.splitlines() if l.startswith("TALLYMAN_EXIT ")), "TALLYMAN_EXIT 1")
        code = int(exit_line.split()[1])
        ver, path, py, plat = (info.split("|") + ["", "", "", ""])[:4]
        rec = next((l.split()[1:3] for l in out.splitlines() if l.startswith("TALLYMAN_RECORD ")), None)
        checks = sandbox.parse_checks(out)
        if code == 124:
            checks.append(Check(id="timeout", claim="probe finished within the time budget", passed=False,
                                observed=f"killed after {timeout}s"))
        elif not checks:
            checks.append(Check(id="crash", claim="probe reported its checks", passed=False,
                                observed=(r.stderr or out)[-600:]))
        return ProbeRun(version=version, platform=f"Linux via WSL ({plat})", python=py, import_path=path,
                        wheel_sha256=releases.wheel_sha256(version), checks=checks, exit_code=code,
                        record_ok=int(rec[0]) if rec and len(rec) == 2 else None,
                        record_files=int(rec[1]) if rec and len(rec) == 2 else None,
                        seconds=round(time.time() - started, 1), stdout_tail=out[-4000:], stderr_tail=r.stderr[-4000:])
    except subprocess.TimeoutExpired:
        return None
    finally:
        shutil.rmtree(src, ignore_errors=True)
