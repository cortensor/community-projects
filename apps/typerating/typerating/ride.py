"""TypeRating check-ride: fly every manoeuvre on three arms against one OpenAI-compatible endpoint.

    python -m typerating.ride --upstream http://127.0.0.1:8765 --model mlx-community/Qwen3-14B-4bit \
        --label qwen3-14b --variants 10

Arms
  stock  OpenMinion SDK as shipped, through a recording proxy
  shim   OpenMinion SDK through a proxy that drops `question_quote` from the injected task_update schema
  raw    a 60-line OpenAI-compatible tool loop with no SDK (control arm), through a recording proxy

Outputs runs/<label>/results.jsonl and wire_<arm>.jsonl; build the card with `python -m typerating.card`.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORTS = {"stock": 8766, "shim": 8767, "raw": 8768}


def _wait(url: str, tries: int = 50) -> None:
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"not reachable: {url}")


def configure_home(home: pathlib.Path, base_url: str, model: str) -> None:
    """Create an isolated OpenMinion home whose only connection is the given endpoint."""
    if (home / ".openminion" / "agents.json").exists():
        cfg = json.loads((home / ".openminion" / "agents.json").read_text())
        conn = cfg["agents"]["openminion"]["model_connections"]["custom-openai-compatible"]
        conn["provider_config_overrides"]["base_url"] = base_url
        conn["models"] = [model]
        (home / ".openminion" / "agents.json").write_text(json.dumps(cfg, indent=2))
        return
    env = dict(os.environ, OPENMINION_HOME=str(home), OPENAI_COMPATIBLE_API_KEY="local-not-secret")
    subprocess.run([sys.executable, "-m", "openminion", "setup", "--provider", "custom-openai-compatible",
                    "--base-url", base_url, "--model", model, "--api-format", "openai-compatible", "--no-chat"],
                   env=env, check=True, capture_output=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upstream", default="http://127.0.0.1:8765")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--arms", default="raw,stock,shim")
    ap.add_argument("--manoeuvres", default="")
    ap.add_argument("--variants", type=int, default=10)
    ap.add_argument("--first", type=int, default=0, help="first variant index (resume an interrupted ride)")
    a = ap.parse_args()

    a.upstream = a.upstream.rstrip("/").removesuffix("/v1")  # accept the base URL with or without /v1
    out_dir = ROOT / "runs" / a.label
    if (out_dir / "results.jsonl").exists() and a.first == 0:
        sys.exit(f"runs/{a.label} already holds a ride; pick a new --label (or --first N to resume)")
    out_dir.mkdir(parents=True, exist_ok=True)
    procs = []
    try:
        for arm in a.arms.split(","):
            cmd = [sys.executable, str(ROOT / "wiretap" / "wiretap.py"), "--listen", str(PORTS[arm]),
                   "--upstream", a.upstream, "--out", str(out_dir / f"wire_{arm}.jsonl")]
            if arm == "shim":
                cmd += ["--shim", "drop-question-quote"]
            procs.append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for arm in a.arms.split(","):
            proxy = f"http://127.0.0.1:{PORTS[arm]}"
            _wait(proxy + "/__mark?tag=boot")
            env = dict(os.environ, OPENAI_COMPATIBLE_API_KEY="local-not-secret")
            if arm != "raw":
                home = ROOT / f".omhome_{arm}"
                configure_home(home, proxy + "/v1", a.model)
                env["OPENMINION_HOME"] = str(home)
            cmd = [sys.executable, "-m", "typerating.arm", "--arm", arm, "--proxy", proxy, "--model", a.model,
                   "--variants", str(a.variants), "--first", str(a.first), "--out", str(out_dir / "results.jsonl"), "--label", a.label]
            if a.manoeuvres:
                cmd += ["--manoeuvres", a.manoeuvres]
            subprocess.run(cmd, env=env, cwd=ROOT, check=False)
    finally:
        for p in procs:
            p.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
