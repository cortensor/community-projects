"""`openminion doctor` once in each cached venv -> data/diagnostics.json (compact, home paths scrubbed)."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import runner
from .verdict import vkey

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "diagnostics.json"
CONFIG = ROOT / ".omhome" / ".openminion" / "agents.json"
HOME = str(Path.home())

# Fallback when a venv has no openminion CLI: the SDK's config probe, the one diagnostic every version has.
PROBE = ("import json,sys;from pathlib import Path;from openminion.services.health.probes import probe_config_exists as p;"
         "r=p(Path(sys.argv[1]));print(json.dumps({'checks':[{'id':r.id,'status':r.status,'message':r.message}]}))")


def scrub(s: str, home: str = "") -> str:
    for h in filter(None, (home, HOME)):
        s = s.replace(h, "~").replace(h.replace("\\", "/"), "~").replace(h.replace("\\", "\\\\"), "~")
    return s


def compact(payload: dict) -> dict:
    """Status, counts and the checks that are not ok; drop the long ok list."""
    checks = payload.get("checks") or []
    summary = payload.get("summary") or {}
    counts = summary.get("counts") or {s: sum(c.get("status") == s for c in checks) for s in ("ok", "warn", "fail")}
    return {"status": summary.get("status") or ("fail" if counts.get("fail") else "ok"), "counts": counts,
            "not_ok": [{"id": c.get("id"), "status": c.get("status"), "message": (c.get("message") or "")[:160]}
                       for c in checks if c.get("status") != "ok"]}


def doctor_one(venv: Path, timeout: int = 180) -> dict:
    exe = venv / ("Scripts/openminion.exe" if os.name == "nt" else "bin/openminion")
    with tempfile.TemporaryDirectory() as home:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
        if isinstance(cfg.get("storage"), dict):  # never let an old version migrate the real state db
            cfg["storage"]["path"] = str(Path(home) / ".openminion" / "state" / "openminion.db")
        (Path(home) / ".openminion").mkdir()
        (Path(home) / ".openminion" / "agents.json").write_text(json.dumps(cfg), encoding="utf-8", newline="\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENMINION_", "PYTHON"))}
        env |= {"OPENMINION_HOME": home, "HOME": home, "USERPROFILE": home}
        if exe.exists():
            cmd, via = [str(exe), "doctor", "--json"], "cli"
        else:
            cmd, via = [str(runner._python(venv)), "-I", "-c", PROBE,
                        str(Path(home) / ".openminion" / "agents.json")], "sdk-probe"
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=env, cwd=home, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"via": via, "status": "timeout"}
        out = r.stdout[r.stdout.find("{"):] if "{" in r.stdout else ""
        try:
            rec = compact(json.loads(out))
        except json.JSONDecodeError:
            rec = {"status": "no-json", "stderr_tail": runner.tail(r.stderr or r.stdout, 300)}
        return json.loads(scrub(json.dumps({"via": via, "rc": r.returncode} | rec), home))


def run_all() -> dict:
    venvs = sorted((p for p in (runner.CACHE / "venvs").glob("*") if p.is_dir()),
                   key=lambda p: (p.name == "dev", vkey(p.name) if p.name != "dev" else ()))
    res = {}
    for v in venvs:
        res[v.name] = doctor_one(v)
        print(f"{v.name}: {res[v.name].get('status')} {res[v.name].get('counts', '')}")
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8", newline="\n")
    return res
