"""Configure a project-local OpenMinion home for TriageMinion, reproducibly.

Does two things:

1. ``openminion setup --provider ollama --model <model> --no-chat`` into
   the chosen OPENMINION_HOME (default: the project's ``.openminion-home``).
2. Patches every Ollama ``timeout_seconds`` in the generated
   ``agents.json`` from the SDK default of 60 to 900.  The default makes
   the documented local route fail out of the box on CPU-only hardware
   (finding K3): OpenMinion composes ~3.7k-token prompts, and at ~15
   tok/s of CPU prompt processing the provider call is killed at exactly
   60 s.  900 s is the value measured working in
   ``logs/phase1-real-model.md``.

Run it through ``scripts/run.sh`` so the proxy variables are stripped:

    scripts/run.sh .venv/bin/python scripts/configure_openminion.py \
        --model qwen2.5:3b-instruct
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_SECONDS = 900


def _openminion_executable() -> str:
    venv_bin = Path(sys.executable).parent / "openminion"
    if venv_bin.exists():
        return str(venv_bin)
    found = shutil.which("openminion")
    if found:
        return found
    raise SystemExit("openminion executable not found; install requirements first")


def _patch_timeouts(agents_json: Path) -> list[str]:
    payload = json.loads(agents_json.read_text(encoding="utf-8"))
    patched: list[str] = []

    def walk(node: object, trail: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if (
                    key == "ollama"
                    and isinstance(value, dict)
                    and "timeout_seconds" in value
                ):
                    old = value["timeout_seconds"]
                    value["timeout_seconds"] = TIMEOUT_SECONDS
                    patched.append(f"{trail}/ollama.timeout_seconds: {old} -> {TIMEOUT_SECONDS}")
                walk(value, f"{trail}/{key}")
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, f"{trail}[{index}]")

    walk(payload, "")
    agents_json.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return patched


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:3b-instruct")
    parser.add_argument(
        "--home",
        default=str(PROJECT_ROOT / ".openminion-home"),
        help="OPENMINION_HOME to create/patch (default: project .openminion-home)",
    )
    args = parser.parse_args()

    home = Path(args.home).resolve()
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    # Belt and braces: run.sh already strips these, but stay correct when
    # this script is invoked directly.
    for var in (
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
        "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    ):
        env.pop(var, None)

    executable = _openminion_executable()
    command = [
        executable,
        "setup",
        "--provider", "ollama",
        "--model", args.model,
        "--no-chat",
    ]
    print("+", " ".join(command), f"(OPENMINION_HOME={home})")
    completed = subprocess.run(command, env=env, check=False)
    if completed.returncode != 0:
        print(f"openminion setup failed with exit code {completed.returncode}")
        return completed.returncode

    agents_json = home / ".openminion" / "agents.json"
    if not agents_json.exists():
        print(f"agents.json not found at {agents_json}")
        return 1
    patched = _patch_timeouts(agents_json)
    for line in patched:
        print("patched", line)
    if not patched:
        print("warning: no ollama timeout_seconds entries found to patch")
    print(f"configured home: {home} (model: {args.model})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
