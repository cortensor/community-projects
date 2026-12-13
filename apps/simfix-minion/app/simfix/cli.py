"""Command line: python -m simfix run <task|all> --provider <name> [--yes|--ask|--deny]
   python -m simfix new <folder> --dut my.v --tb my_tb.v [--spec spec.md]  (wrap your own design)"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # project root (has tasks/, runs/)
TASKS = ROOT / "tasks"
# OpenMinion config + state. Kept outside the repo: OpenMinion insists the config file is
# chmod 600, which some mounted/synced folders cannot keep.
HOME = Path(os.environ.get("SIMFIX_HOME", Path.home() / ".simfix-cortensor"))


def _task_dirs(name: str) -> list[Path]:
    if name == "all":
        return sorted(p for p in TASKS.iterdir() if (p / "task.json").is_file())
    p = Path(name)
    if not p.is_dir():
        p = TASKS / name
    if not (p / "task.json").is_file():
        sys.exit(f"unknown task: {name} (try: python -m simfix tasks)")
    return [p]


def _approver(mode: str):
    def ask(tool: str, args: dict, approval_id: str) -> bool:
        print(f"\n--- OpenMinion asks to run `{tool}` ---")
        if tool == "propose_patch":
            print(f"file:   {args.get('file')}\nreason: {args.get('reason')}")
            print(f"- {args.get('old')}\n+ {args.get('new')}")
        else:
            print(json.dumps(args, indent=2))
        return input("approve? [y/N] ").strip().lower() in ("y", "yes")
    return {"ask": ask, "yes": lambda *a: True, "deny": lambda *a: False}[mode]


def cmd_tasks(_a) -> None:
    for p in _task_dirs("all"):
        t = json.loads((p / "task.json").read_text())
        print(f"{p.name:14s} {t.get('bug_class', '')}")


def cmd_run(a) -> int:
    from .config import make_config, setup_env
    setup_env(HOME)
    base_url = a.base_url
    srv = None
    if a.provider == "mock":
        from .mock_llm import start_background
        HOME.mkdir(parents=True, exist_ok=True)
        srv, base_url = start_background(TASKS, HOME / "mock_requests.jsonl", a.mock_mode)
        print(f"[mock] scripted stand-in model at {base_url} (not an AI; for keyless tests)")
    cfg = make_config(HOME / a.provider, a.provider, a.model, base_url)
    pacer = None
    if a.provider != "mock":
        from .config import DEFAULT_PACE, get_base_url, set_base_url
        from .pacer import start_pacer
        pace = DEFAULT_PACE.get(a.provider, 0.0) if a.pace is None else a.pace
        if pace >= 0:
            upstream = get_base_url(cfg)
            pacer, local = start_pacer(upstream, min_interval=pace)
            set_base_url(cfg, local)
            print(f"[pace] {a.provider}: one model request every {pace:.0f}s at most, waits out rate limits")
    from .agent import run_fix
    rows = []
    for td in _task_dirs(a.task):
        print(f"\n=== {td.name} ===")
        rec = run_fix(td, config_path=str(cfg), approve=_approver(a.approve), runs_dir=ROOT / "runs",
                      model=None, timeout_seconds=a.timeout, use_reviewer=not a.no_reviewer)
        rep = rec.agent_report or {}
        print(f"before: {rec.before['status']:13s} {rec.before['result_line']}")
        print(f"after:  {rec.after['status']:13s} {rec.after['result_line']}")
        print(f"tools:  {' > '.join(c['tool'] for c in rec.tool_calls)}")
        print(f"agent:  {rep.get('status', '-')} | {rep.get('root_cause', rec.agent_text[:160])}")
        if rec.diff:
            print(rec.diff.rstrip())
        if rec.error:
            print(f"error:  {rec.error[:300]}")
        print(f"outcome: {rec.outcome}  (harness re-ran the sim; verified fixed = {rec.verified_fixed})  [{rec.seconds}s]")
        print(f"record: {Path(rec.workspace) / 'record.json'}")
        rows.append(rec)
    if len(rows) > 1:
        ok = sum(r.verified_fixed for r in rows)
        print(f"\nverified fixed: {ok}/{len(rows)}")
    if srv:
        srv.shutdown()
    if pacer:
        pacer.shutdown()
    return 0 if all(r.verified_fixed for r in rows) else 1


def cmd_new(a) -> int:
    """Wrap your own design + self-checking testbench as a SimFix task folder."""
    import shutil
    from .sim import run_sim
    dest = Path(a.folder)
    if dest.exists() and any(dest.iterdir()):
        sys.exit(f"{dest} exists and is not empty")
    for f in (a.dut, a.tb) + ((a.spec,) if a.spec else ()):
        if not Path(f).is_file():
            sys.exit(f"not a file: {f}")
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(a.dut, dest / "dut.v")
    shutil.copyfile(a.tb, dest / "tb.v")
    spec = Path(a.spec).read_text() if a.spec else (
        f"# {dest.name}\n\nDescribe what the design is supposed to do. The agent reads this file "
        "to decide what \"correct\" means, so the more precise, the better.\n")
    (dest / "spec.md").write_text(spec)
    (dest / "task.json").write_text(json.dumps(
        {"title": a.title or dest.name, "bug_class": a.title or "your design"}, indent=1) + "\n")
    r = run_sim(dest)
    print(f"created {dest}  (dut.v, tb.v, spec.md, task.json)")
    print(f"baseline: {r.status}  {r.summary().splitlines()[0]}")
    if r.status == "no_result":
        print("note: the testbench must print a line starting with `RESULT: PASS` or `RESULT: FAIL`.")
    elif r.status == "pass":
        print("note: the testbench already passes, so there is nothing to fix.")
    elif r.status == "fail":
        print(f"next: python -m simfix run {dest} --provider gemini")
    return 0 if r.status == "fail" else 1


def cmd_doctor(a) -> int:
    import subprocess
    from .config import make_config, setup_env
    setup_env(HOME)
    cfg = make_config(HOME / a.provider, a.provider, a.model, a.base_url)
    return subprocess.call([sys.executable, "-m", "openminion", "--config", str(cfg), "doctor"],
                           cwd=cfg.parent.parent, env=dict(os.environ))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="simfix", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tasks", help="list the bundled Verilog tasks").set_defaults(fn=cmd_tasks)
    r = sub.add_parser("run", help="fix one task (or all) with an OpenMinion agent")
    r.add_argument("task")
    r.add_argument("--provider", default="mock",
                   help="mock | gemini | groq | cortensor-portal | cerebras | openrouter | openai | ollama")
    r.add_argument("--model", default=None)
    r.add_argument("--base-url", default=None)
    g = r.add_mutually_exclusive_group()
    g.add_argument("--yes", dest="approve", action="store_const", const="yes", help="approve every patch")
    g.add_argument("--deny", dest="approve", action="store_const", const="deny", help="decline every patch")
    r.set_defaults(approve="ask")
    r.add_argument("--timeout", type=float, default=600.0)
    r.add_argument("--no-reviewer", action="store_true")
    r.add_argument("--pace", type=float, default=None,
                   help="seconds between model requests (default by provider; -1 turns the pacer off)")
    r.add_argument("--mock-mode", default="fix", choices=["fix", "wrong_first", "raw_json", "same_purpose"])
    r.set_defaults(fn=cmd_run)
    n = sub.add_parser("new", help="wrap your own design + self-checking testbench as a task")
    n.add_argument("folder")
    n.add_argument("--dut", required=True, help="the design file (one module, or several in one file)")
    n.add_argument("--tb", required=True, help="testbench that prints RESULT: PASS/FAIL (MISMATCH lines help)")
    n.add_argument("--spec", default=None, help="markdown spec; a stub is written if omitted")
    n.add_argument("--title", default=None)
    n.set_defaults(fn=cmd_new)
    d = sub.add_parser("doctor", help="run `openminion doctor` against this project's config")
    d.add_argument("--provider", default="mock")
    d.add_argument("--model", default=None)
    d.add_argument("--base-url", default=None)
    d.set_defaults(fn=cmd_doctor)
    a = ap.parse_args(argv)
    return a.fn(a) or 0
