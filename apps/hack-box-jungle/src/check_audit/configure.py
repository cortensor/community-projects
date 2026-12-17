"""Write the OpenMinion config this project needs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REQUEST_SECONDS = 420
COMPARER = "comparer.json"  # notebook.py looks for it next to the main config


def write_config(path: Path, provider: str, model: str, base_url: str = "") -> None:
    """Use OpenMinion's own setup, then turn off what a one-shot review does not need."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    done = subprocess.run(
        [
            sys.executable, "-m", "openminion", "--config", str(path), "setup",
            "--provider", provider, "--model", model, "--no-chat",
        ],
        capture_output=True, text=True, check=False,
    )
    if done.returncode != 0 or not path.is_file():
        raise RuntimeError(f"openminion setup failed: {(done.stderr or done.stdout)[-400:]}")
    config = json.loads(path.read_text("utf-8"))
    # Otherwise every turn starts with an extra model call that looks for facts
    # about the user. There is no user here, only a stranger's code.
    config.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": False}
    # On Cortensor a good answer can take five minutes. notebook.py asks again in parallel meanwhile.
    config["providers"]["openai"]["timeout_seconds"] = REQUEST_SECONDS
    for agent in config["agents"].values():
        for connection in agent.get("model_connections", {}).values():
            connection["provider_config_overrides"]["timeout_seconds"] = REQUEST_SECONDS
    if base_url:
        config["providers"]["openai"]["base_url"] = base_url
        for agent in config["agents"].values():
            for connection in agent.get("model_connections", {}).values():
                connection["provider_config_overrides"]["base_url"] = base_url
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="check-configure", description=__doc__)
    parser.add_argument("--provider", default="cortensor-portal")
    parser.add_argument("--model", default="oss-20b", help="the model that writes the joined line; it has to call a tool")
    parser.add_argument("--comparer", default="", help="a second model that compares the notes, such as gemma4")
    parser.add_argument("--path", type=Path, default=Path(".openminion/agents.json"))
    parser.add_argument("--base-url", default="", help="only to measure through a local proxy")
    args = parser.parse_args()
    try:
        write_config(args.path, args.provider, args.model, args.base_url)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Saved {args.path} ({args.provider}, {args.model}). The key stays in the environment.")
    second = args.path.with_name(COMPARER)
    if args.comparer:
        try:
            write_config(second, args.provider, args.comparer, args.base_url)
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 2
        print(f"Saved {second} ({args.provider}, {args.comparer}). It compares, and {args.model} writes the list.")
    else:
        second.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
