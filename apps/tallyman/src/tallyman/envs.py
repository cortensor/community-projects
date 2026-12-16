"""One cached virtual environment per published openminion version (plus `dev` from source)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .releases import PACKAGE, cache_dir

PLACEHOLDER_URL = "http://127.0.0.1:9/v1"
DEV_SPEC = os.environ.get("TALLYMAN_DEV_SPEC", f"{PACKAGE} @ git+https://github.com/openminion/openminion.git@dev")
PYTHON = os.environ.get("TALLYMAN_PYTHON", "3.12")


class EnvError(RuntimeError):
    pass


def env_dir(version: str) -> Path:
    return cache_dir() / "envs" / f"om-{version}"


def _bin(root: Path, name: str) -> Path:
    return root / ("Scripts" if os.name == "nt" else "bin") / (f"{name}.exe" if os.name == "nt" else name)


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise EnvError(f"{' '.join(cmd[:4])}... failed: {(r.stderr or r.stdout)[-800:]}")
    return r


def python_for(version: str) -> Path:
    """Return the interpreter of an environment with exactly `openminion==version` installed."""
    root = env_dir(version)
    py = _bin(root, "python")
    marker = root / ".tallyman-ready"
    if marker.exists() and py.exists():
        return py
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    root.parent.mkdir(parents=True, exist_ok=True)
    spec = DEV_SPEC if version == "dev" else f"{PACKAGE}=={version}"
    uv = shutil.which("uv")
    if uv:
        _run([uv, "venv", "--python", PYTHON, "-q", str(root)])
        _run([uv, "pip", "install", "-q", "--compile-bytecode", "--python", str(py), spec])
    else:
        _run([sys.executable, "-m", "venv", str(root)])
        _run([str(py), "-m", "pip", "install", "-q", spec])
        _run([str(py), "-m", "compileall", "-q", str(root / "Lib" if os.name == "nt" else root / "lib")])
    info = _run([str(py), "-c", f"import {PACKAGE},platform;print({PACKAGE}.__version__);print({PACKAGE}.__file__);print(platform.python_version())"])
    installed, import_path, pyver = info.stdout.strip().splitlines()[:3]
    if version != "dev" and installed != version:
        raise EnvError(f"asked for {version}, environment reports {installed}")
    _write_config_template(py, root)
    ok, listed = verify_record(py)
    (root / "env.json").write_text(json.dumps({"version": installed, "import_path": import_path, "python": pyver,
                                               "record_ok": ok, "record_files": listed}), encoding="utf-8")
    marker.write_text("ok", encoding="utf-8")
    return py


def verify_record(py: Path) -> tuple[int, int]:
    """Hash every installed file listed in the package's RECORD; return (matching, listed-with-hash)."""
    code = (
        "import base64,hashlib,importlib.metadata as m,pathlib\n"
        "d=m.distribution('openminion');ok=n=0\n"
        "for f in d.files or []:\n"
        "    if not f.hash: continue\n"
        "    n+=1;p=pathlib.Path(f.locate())\n"
        "    if p.exists():\n"
        "        h=base64.urlsafe_b64encode(hashlib.new(f.hash.mode,p.read_bytes()).digest()).rstrip(b'=').decode()\n"
        "        ok+=h==f.hash.value\n"
        "print(ok,n)\n"
    )
    out = _run([str(py), "-c", code]).stdout.split()
    return int(out[0]), int(out[1])


def env_info(version: str) -> dict:
    p = env_dir(version) / "env.json"
    if not p.exists():
        return {}
    info = json.loads(p.read_text(encoding="utf-8"))
    if "record_files" not in info or "python" not in info:  # environments provisioned by an older Tallyman
        py = _bin(env_dir(version), "python")
        info["record_ok"], info["record_files"] = verify_record(py)
        info.setdefault("python", _run([str(py), "-c", "import platform;print(platform.python_version())"]).stdout.strip())
        p.write_text(json.dumps(info), encoding="utf-8")
    return info


def config_template(version: str) -> Path | None:
    p = env_dir(version) / "agents.template.json"
    return p if p.exists() else None


def _write_config_template(py: Path, root: Path) -> None:
    """Run this version's own setup once against a placeholder endpoint and keep the result as a template."""
    with tempfile.TemporaryDirectory(prefix="tallyman-setup-") as tmp:
        env = dict(os.environ, OPENMINION_HOME=tmp, OPENMINION_DATA_ROOT=str(Path(tmp) / ".openminion"),
                   OPENAI_COMPATIBLE_API_KEY="placeholder-not-a-secret", PYTHONIOENCODING="utf-8")
        r = subprocess.run([str(py), "-m", PACKAGE, "setup", "--no-chat", "--provider", "custom-openai-compatible",
                            "--base-url", PLACEHOLDER_URL, "--model", "scripted-model"],
                           capture_output=True, text=True, env=env, cwd=tmp)
        found = list(Path(tmp).rglob("agents.json"))
        if r.returncode == 0 and found:
            shutil.copyfile(found[0], root / "agents.template.json")
