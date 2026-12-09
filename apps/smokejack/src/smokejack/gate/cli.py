"""``smokejack gate``: discover an MCP server's tools and write a permission policy for OpenMinion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import patch as patchmod
from .classify import ACTIONS, Classification, apply_user_overrides


def _log(msg: str = "") -> None:
    print(msg, file=sys.stderr, flush=True)


def _ask(question: str) -> bool:
    if not sys.stdin.isatty():
        return False
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def add_gate_parser(sub) -> None:
    g = sub.add_parser(
        "gate",
        help="write an OpenMinion permission policy for an MCP server",
        description="Discover an MCP server's tools (no model call), classify each one as allow, ask or deny, "
        "and patch agents.json with action_policy rules, an MCP approval block and an exposure filter.",
        usage="smokejack gate [options] -- SERVER_COMMAND [ARGS...]",
    )
    g.add_argument("server_command", nargs=argparse.REMAINDER, help="stdio MCP server command, after --")
    g.add_argument("--name", help="server name in the config (default: derived from the command)")
    g.add_argument("--config", help="agents.json to patch (default: $OPENMINION_HOME/.openminion/agents.json)")
    g.add_argument("--agent", help="agent id whose exposure filter is patched (default: the default agent)")
    g.add_argument("--trust", action="store_true", help="start the server without asking (it runs its code)")
    g.add_argument("--dry-run", action="store_true", help="print the plan and diff, write nothing")
    g.add_argument("--yes", action="store_true", help="approve the write without asking (CI and demos)")
    g.add_argument("--review", action="store_true",
                   help="ask an OpenMinion agent to second-guess the ambiguous tools (one model call, advisory)")
    g.add_argument("--apply-review", action="store_true", help="use the reviewer's answer for the ambiguous tools")
    g.add_argument("--override", action="append", default=[], metavar="TOOL=ACTION",
                   help="force an action for one tool (allow, ask or deny); repeatable")
    g.add_argument("--json", dest="as_json", action="store_true", help="print the plan as JSON instead of a table")
    g.set_defaults(func=cmd_gate)


def _table(items: list[Classification]) -> str:
    rows = [("tool", "smokejack", "openminion", "note")]
    for c in items:
        om = f"{c.om_posture['min_scope']}/{c.om_posture['risk']}" + ("+dangerous" if c.om_posture["dangerous"] else "")
        mark = ""
        if c.disagrees:
            mark = f"differs ({c.direction})"
        if c.review:
            mark += f" review:{c.review['action']}"
        rows.append((c.remote_name, c.action.upper(), om, mark.strip()))
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    lines = []
    for i, r in enumerate(rows):
        lines.append("  ".join(r[j].ljust(widths[j]) for j in range(4)).rstrip())
        if i == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


def cmd_gate(args: argparse.Namespace) -> int:
    from .discover import DiscoveryError, default_server_name, discover

    command = list(args.server_command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        _log("smokejack gate: give the server command after --, for example: smokejack gate -- python server.py")
        return 2
    overrides: dict[str, str] = {}
    for o in args.override:
        tool, _, action = o.partition("=")
        if action not in ACTIONS or not tool:
            _log(f"smokejack gate: bad --override '{o}', use TOOL=allow|ask|deny")
            return 2
        overrides[tool] = action

    config_path = Path(args.config).expanduser() if args.config else patchmod.default_config_path()
    try:
        cfg = patchmod.load_config_dict(config_path)
        agent_id = patchmod.pick_agent(cfg, args.agent)
    except (FileNotFoundError, ValueError) as exc:
        _log(f"smokejack gate: {exc}")
        return 2

    # the config will be read from another working directory: pin the interpreter and relative script paths
    from ..runner import resolve_command

    command = resolve_command(command)
    command = [str(Path(a).resolve()) if i > 0 and not a.startswith("-") and Path(a).is_file() else a
               for i, a in enumerate(command)]
    name = args.name or default_server_name(command)
    if not args.trust:
        _log("To list the tools, Smokejack has to start this command as a trusted MCP server.")
        _log("That runs the server's code on this machine:")
        _log(f"    {' '.join(command)}")
        if not _ask("Start it?"):
            _log("Not started. Use --trust to skip this question." if sys.stdin.isatty()
                 else "Not started: there is no terminal to ask on. Use --trust to skip this question.")
            return 3

    try:
        items, server_cfg = discover(command, name)
    except DiscoveryError as exc:
        _log(f"smokejack gate: could not list tools: {exc}")
        return 4

    missing = apply_user_overrides(items, overrides)
    if missing:
        _log(f"smokejack gate: --override names no tool of this server: {', '.join(missing)}")
        return 2

    review_note = ""
    if args.review:
        from .review import review_ambiguous

        n, err = review_ambiguous(items)
        review_note = f"reviewer answered for {n} ambiguous tool(s)" + (f"; problem: {err}" if err else "")
        if args.apply_review:
            for c in items:
                if c.review and not c.overridden_by_user:
                    c.action = c.review["action"]
                    c.reason = f"{c.action.capitalize()}: reviewer: {c.review['reason']}"
                    c.disagrees = c.om_action != c.action

    plan = patchmod.Plan(server=server_cfg.name, command=command, agent_id=agent_id, items=items)
    new_cfg = patchmod.apply_plan(cfg, plan)

    if args.as_json:
        print(json.dumps({"server": plan.server, "agent": agent_id, "tools": [c.to_dict() for c in items]}, indent=2))
    else:
        print(f"Server '{plan.server}': {len(items)} tools\n")
        print(_table(items))
        print()
        for c in items:
            print(f"- {c.remote_name}: {c.reason}")
        diffs = [c for c in items if c.disagrees]
        if diffs:
            print("\nWhere Smokejack and OpenMinion's own posture disagree:")
            for c in diffs:
                print(f"- {c.remote_name}: OpenMinion would {c.om_action} "
                      f"({c.om_posture['min_scope']}, risk {c.om_posture['risk']}); Smokejack says {c.action}.")
        if review_note:
            print(f"\nReview: {review_note}")

    diff = patchmod.make_diff(cfg, new_cfg, config_path.name)
    if not diff:
        print("\nThe config already contains this policy. Nothing to write.")
        return 0
    print(f"\nPatch for {config_path.name}:\n")
    print(diff)
    if args.dry_run:
        print("Dry run: nothing written.")
        return 0
    print("This also sets trusted=true for the server, because OpenMinion will not start an untrusted stdio server.")
    if not (args.yes or _ask(f"Write these changes to {config_path.name}?")):
        print("Not written.")
        return 3
    backup = patchmod.backup_and_write(config_path, new_cfg)
    print(f"Backup: {backup.name}")
    checks = patchmod.verify(config_path, plan)
    for ok, msg in checks:
        print(f"  {'ok  ' if ok else 'FAIL'} {msg}")
    if not all(ok for ok, _ in checks):
        import shutil

        shutil.copy2(backup, config_path)
        print("Verification failed: the original config was restored.", file=sys.stderr)
        return 5
    print("Verified: OpenMinion's own parser reads the new policy.")
    return 0
