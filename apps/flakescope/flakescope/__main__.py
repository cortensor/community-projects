"""FlakeScope CLI.

python -m flakescope --target examples/order_agent.py --config examples/agents.json --runs 8
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from . import catalog, probe
from .report import render


def _approval(max_runs: int, auto_yes: bool):
    def approve(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        runs = int(args.get("runs", 0) or 0)
        print(f"[approval] {tool_name}({json.dumps(args)}) id={approval_id}", flush=True)
        if tool_name != "run_probe" or not 0 < runs <= max_runs:
            print("[approval] denied: outside the probe budget", flush=True)
            return False
        if auto_yes:
            print(f"[approval] approved: {runs} runs within budget {max_runs}", flush=True)
            return True
        return input(f"Run {runs} probe runs (spends model tokens)? [y/N] ").strip().lower() == "y"

    return approve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="flakescope", description=__doc__)
    parser.add_argument("--target", type=Path, required=True, help="agent script to probe")
    parser.add_argument("--config", type=Path, required=True, help="agents.json for the target")
    parser.add_argument("--runs", type=int, default=8)
    parser.add_argument("--max-runs", type=int, default=12, help="approval budget")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--yes", action="store_true", help="approve runs within budget")
    parser.add_argument("--no-agent", action="store_true", help="deterministic probe only")
    args = parser.parse_args(argv)

    out = args.out or Path("runs") / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)

    if args.no_agent:
        trials = probe.run_trials(args.target, args.config, min(args.runs, args.max_runs), out)
        probe.save(trials, out / "trials.json")
        report, note = None, "deterministic probe only (--no-agent)"
    else:
        from . import agent as fs_agent
        from openminion import AgentOutputValidationError, ProviderError

        # The reviewer agent keeps its own OpenMinion data, apart from the probed runs.
        home = (out / "reviewer").resolve()
        (home / ".openminion").mkdir(parents=True, exist_ok=True)
        shutil.copy(args.config, home / ".openminion" / "agents.json")
        os.environ["OPENMINION_HOME"] = str(home)
        os.environ["OPENMINION_DATA_ROOT"] = str(home / ".openminion")

        fs_agent.SESSION = fs_agent.ProbeSession(
            target=args.target, config=args.config, out_dir=out,
            max_runs=args.max_runs, python=sys.executable,
        )
        reviewer = fs_agent.build_agent(
            str(home / ".openminion" / "agents.json"), session_id=f"flakescope-{out.name}"
        )
        note = ""
        try:
            with reviewer:
                result = reviewer.run(
                    f"Probe {args.target.name} with {args.runs} runs and review its reliability.",
                    approval_callback=_approval(args.max_runs, args.yes),
                    timeout_seconds=1800,
                )
            report = result.output
        except AgentOutputValidationError as exc:
            report, note = None, f"reviewer reply did not match ProbeReport: {exc}"
        except ProviderError as exc:
            report, note = None, f"reviewer provider failed: {exc}"
        trials = fs_agent.SESSION.trials
        if not trials:
            print(f"No probe ran. {note}", file=sys.stderr)
            return 2

    summary = probe.summarize(trials)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    markdown = render(args.target.name, summary, trials, report, note, catalog.lookup)
    (out / "report.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"\nWrote {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
