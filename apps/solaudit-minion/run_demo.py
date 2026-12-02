"""One-command reproducible demo entrypoint for SolAuditMinion (Cortensor Hackathon #5).

Default mode (`python run_demo.py`) runs the full real OpenMinion 0.1.24 APIRuntime + Agent +
subagent() + PolicyCtl + MemoryBundle + submit_turn() pipeline against a zero-dependency local
OpenAI-compatible loopback server ($0, zero API keys, ~5 seconds).

For a live remote/local model run, pass:
  python run_demo.py --provider openrouter --model google/gemma-4-31b-it:free
  python run_demo.py --provider cortensor --model gpt-oss-20b
  python run_demo.py --provider ollama --model qwen2.5:3b
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from solaudit_minion.cli import main as cli_main


def main() -> int:
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        # Clean demo state so repeated `python run_demo.py` runs deterministically show v1 -> v2 delta
        if "--state-dir" not in args:
            default_state = Path("runs/demo_state")
            if default_state.exists():
                shutil.rmtree(default_state, ignore_errors=True)
        return cli_main(["demo", *args])
    return cli_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
