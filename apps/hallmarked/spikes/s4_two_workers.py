"""S4: two workers at once, separate homes; check outputs and files for collisions."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_HOME = Path.home() / ".openminion"


def listing(root: Path) -> dict[str, tuple[int, float]]:
    if not root.exists():
        return {}
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime)
            for p in root.rglob("*") if p.is_file()}


def main() -> int:
    base = Path(tempfile.mkdtemp(prefix="om-s4-"))
    before_default = listing(DEFAULT_HOME)
    procs, outs = [], {}
    for name, text in (("w1", "alpha from worker one"), ("w2", "bravo from worker two")):
        out = base / f"{name}.json"
        outs[name] = (out, text, base / f"home-{name}")
        procs.append(subprocess.Popen([sys.executable, str(HERE / "s4_worker.py"), "--home",
                                       str(base / f"home-{name}"), "--name", name, "--text", text,
                                       "--out", str(out)], stderr=subprocess.DEVNULL))
    codes = [p.wait() for p in procs]
    print("exit codes", codes)
    recs = {}
    for name, (out, text, home) in outs.items():
        rec = json.loads(out.read_text())
        recs[name] = rec
        other = "w2" if name == "w1" else "w1"
        print(name, "error=", rec["error"], "| own text in output:", text in (rec["output"] or ""),
              "| other's text in output:", outs[other][1] in (rec["output"] or ""),
              "| elapsed", rec["elapsed_s"])
        files = listing(home)
        print(f"  {name} home files: {len(files)}; mentions other worker's session in any file:",
              any(f"s4-{other}".encode() in (home / f).read_bytes() for f in files))
    overlap = (recs["w1"]["started"] < recs["w2"]["finished"]) and (recs["w2"]["started"] < recs["w1"]["finished"])
    print("turns overlapped in time:", overlap)
    after_default = listing(DEFAULT_HOME)
    print("default home", DEFAULT_HOME, "exists:", DEFAULT_HOME.exists(),
          "changed:", before_default != after_default)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
