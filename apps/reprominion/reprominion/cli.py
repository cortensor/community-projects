"""Command line interface for ReproMinion."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

from .demo import DEFAULT_ISSUES, run_demo
from .github_issue import IssueFetchError, parse_issue_ref
from .models import IssueRef, ReproPlan, Verdict
from .report import print_summary
from .runtime_info import describe_runtime
from .skills import install_skill, skill_store_summary
from .workflow import ReproWorkflow, run_publish_gate


def _maybe_set_home(workspace: Path) -> None:
    if os.environ.get("OPENMINION_HOME"):
        return
    default_home = workspace / ".om-home"
    if (default_home / ".openminion" / "agents.json").exists():
        os.environ["OPENMINION_HOME"] = str(default_home)


def _fake_planner(path: str) -> Callable[[str, dict[str, Any] | None], ReproPlan]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else [data]
    plans = [ReproPlan.model_validate(item) for item in items]
    index = {"i": 0}

    def planner(_prompt: str, _previous: dict[str, Any] | None) -> ReproPlan:
        idx = min(index["i"], len(plans) - 1)
        index["i"] += 1
        return plans[idx]

    return planner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reprominion",
        description=(
            "Turn a GitHub bug report into a minimal, runnable reproduction using "
            "OpenMinion agents, a sandbox and deterministic verdicts."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version="reprominion 0.1.0",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ------------------------------------------------------------- reproduce
    rep = sub.add_parser(
        "reproduce",
        help="Reproduce one GitHub issue and write out/<issue>/{repro.py,REPORT.md,verdict.json,run.log}",
    )
    rep.add_argument("issue", help="GitHub issue URL, owner/repo#123, #123 or 123")
    rep.add_argument("--repo", default="openminion/openminion", help="Default repo for bare issue numbers")
    rep.add_argument("--package", default="openminion", help="Package to pin in the sandbox")
    rep.add_argument("--version", "--version-pin", "--pkg-version", dest="pkg_version", default="0.1.27", help="Package version to pin in the sandbox (default: 0.1.27)")
    rep.add_argument("--max-attempts", type=int, default=3)
    rep.add_argument("--timeout", type=float, default=60.0, help="Per-run script timeout in seconds")
    rep.add_argument("--turn-timeout", type=float, default=240.0, help="Per-agent-turn timeout in seconds")
    rep.add_argument("--out-root", default=None, help="Directory for out/<issue> (default: ./out)")
    rep.add_argument("--workspace", default=None, help="Project workspace (default: current directory)")
    rep.add_argument("--with-skill", action="store_true", help="Run a skill.get scout turn before planning")
    rep.add_argument("--no-memory", action="store_true", help="Skip memory recall/save turns")
    rep.add_argument("--no-verify", action="store_true", help="Skip the determinism re-run (subagent)")
    rep.add_argument("--publish", choices=["none", "deny", "allow"], default="none", help="After the verdict, exercise the approval-gated publish_comment tool")
    rep.add_argument("--existing", action="store_true", help="Allow reuse of an existing out/<issue>/issue.json cache")
    rep.add_argument("--no-intake", action="store_true", help="Skip the intake agent turn (requires an existing issue cache with --existing)")
    rep.add_argument("--fake-plan", default=None, help="Offline/testing hook: JSON file with one ReproPlan (or a list); disables model agents")
    rep.add_argument("--json", action="store_true", help="Print a machine-readable result summary")
    rep.add_argument("--openminion-home", default=None, help="Override OPENMINION_HOME")

    # ------------------------------------------------------------------ demo
    demo = sub.add_parser("demo", help="Reproduce pinned real openminion issues end to end (real model)")
    demo.add_argument("--issues", default=",".join(str(n) for n in DEFAULT_ISSUES), help="Comma-separated issue numbers")
    demo.add_argument("--version", "--version-pin", "--pkg-version", dest="pkg_version", default="0.1.27")
    demo.add_argument("--max-attempts", type=int, default=2)
    demo.add_argument("--timeout", type=float, default=60.0)
    demo.add_argument("--turn-timeout", type=float, default=240.0)
    demo.add_argument("--demo-dir", default=None, help="Directory for copied evidence (default: ./demo)")
    demo.add_argument("--out-root", default=None)
    demo.add_argument("--workspace", default=None)
    demo.add_argument("--skip-doctor", action="store_true")
    demo.add_argument("--no-publish-gate", action="store_true")
    demo.add_argument("--no-memory", action="store_true")
    demo.add_argument("--no-verify", action="store_true")
    demo.add_argument("--json", action="store_true")

    # ---------------------------------------------------------------- publish
    pub = sub.add_parser("publish", help="Exercise the approval-gated publish_comment tool for a finished issue")
    pub.add_argument("issue")
    pub.add_argument("--repo", default="openminion/openminion")
    pub.add_argument("--decision", choices=["deny", "allow"], default="deny")
    pub.add_argument("--out-root", default=None)
    pub.add_argument("--workspace", default=None)
    pub.add_argument("--json", action="store_true")

    # ---------------------------------------------------------------- skill
    skill = sub.add_parser("install-skill", help="Ingest + admit the bundled issue-reproduction SKILL.md")
    skill.add_argument("--workspace", default=None)
    skill.add_argument("--agent-id", default="openminion")
    skill.add_argument("--json", action="store_true")

    # --------------------------------------------------------------- doctor
    doc = sub.add_parser("doctor", help="Run `openminion doctor --check-turn --json` and keep the output")
    doc.add_argument("--workspace", default=None)
    doc.add_argument("--out", default=None, help="Directory for doctor.json (default: ./out/diagnostics)")
    doc.add_argument("--json", action="store_true")

    return parser


def _workspace(args: argparse.Namespace) -> Path:
    return Path(args.workspace or ".").resolve()


def cmd_reproduce(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    _maybe_set_home(workspace)
    ref = parse_issue_ref(args.issue, default_repo=args.repo)
    out_root = Path(args.out_root).resolve() if args.out_root else workspace / "out"

    planner = None
    use_agents = True
    if args.fake_plan:
        planner = _fake_planner(args.fake_plan)
        use_agents = False

    existing_issue = None
    if args.existing:
        cache_path = out_root / str(ref.number) / "issue.json"
        if cache_path.exists():
            try:
                existing_issue = json.loads(cache_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                existing_issue = None

    workflow = ReproWorkflow(
        workspace,
        ref,
        package=args.package,
        version=args.pkg_version,
        max_attempts=args.max_attempts,
        timeout_s=args.timeout,
        turn_timeout_s=args.turn_timeout,
        use_agents=use_agents,
        planner=planner,
        issue=existing_issue,
        out_root=out_root,
        enable_intake=not args.no_intake,
        enable_skill=args.with_skill,
        enable_memory=not args.no_memory,
        enable_verifier=not args.no_verify,
        openminion_home=args.openminion_home,
    )
    report = workflow.run()

    publish_info = None
    if args.publish != "none":
        publish_info = run_publish_gate(
            workspace,
            ref,
            decision=args.publish,
            report=report,
            out_dir=out_root / str(ref.number),
            turn_timeout_s=args.turn_timeout,
        )

    if args.json:
        payload = {
            "issue": report.issue,
            "verdict": report.verdict.value,
            "reason": report.reason,
            "attempts": report.attempts,
            "max_attempts": report.max_attempts,
            "package": report.package,
            "version": report.version,
            "out_dir": str(workflow.out_dir),
            "repro_path": str(workflow.out_dir / "repro.py"),
            "report_path": str(workflow.out_dir / "REPORT.md"),
            "verdict_path": str(workflow.out_dir / "verdict.json"),
            "log_path": str(workflow.out_dir / "run.log"),
            "exit_code": report.exit_code,
            "timed_out": report.timed_out,
            "determinism": report.determinism.model_dump() if report.determinism else None,
            "criterion_results": [c.model_dump() for c in report.criterion_results],
            "degraded": report.degraded,
            "notes": report.notes,
            "model": report.model,
            "timing": report.timing,
            "publish": publish_info,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"ReproMinion: {ref.repo}#{ref.number} on {args.package}=={args.pkg_version}")
        print_summary(report)
        print(f"  attempts: {report.attempts}/{report.max_attempts}")
        print(f"  repro:    {workflow.out_dir / 'repro.py'}")
        print(f"  report:   {workflow.out_dir / 'REPORT.md'}")
        print(f"  verdict:  {workflow.out_dir / 'verdict.json'}")
        print(f"  log:      {workflow.out_dir / 'run.log'}")
        if publish_info:
            print(
                f"  publish gate ({publish_info['decision']}): "
                f"tool_calls={publish_info.get('tool_calls')} "
                f"draft={publish_info.get('draft_path') or 'none'}"
            )
        for note in report.degraded:
            print(f"  degraded: {note}", file=sys.stderr)
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    issues = []
    for token in str(args.issues).split(","):
        token = token.strip()
        if token:
            issues.append(int(token.lstrip("#")))
    manifest = run_demo(
        workspace=workspace,
        issues=issues,
        version=args.pkg_version,
        max_attempts=args.max_attempts,
        timeout_s=args.timeout,
        turn_timeout_s=args.turn_timeout,
        demo_dir=args.demo_dir,
        out_root=args.out_root,
        skip_doctor=args.skip_doctor,
        publish_gate=not args.no_publish_gate,
        memory=not args.no_memory,
        verifier=not args.no_verify,
    )
    if args.json:
        print(json.dumps(
            {
                "verdicts": manifest.get("verdicts"),
                "issues": [
                    {
                        "issue": issue.get("issue"),
                        "verdict": issue.get("verdict"),
                        "attempts": issue.get("attempts"),
                        "total_latency_s": issue.get("total_latency_s"),
                        "reason": issue.get("reason"),
                        "error": issue.get("error"),
                    }
                    for issue in manifest.get("issues", [])
                ],
                "demo_dir": manifest.get("demo_dir"),
                "total_latency_s": manifest.get("total_latency_s"),
                "model": manifest.get("model"),
                "doctor": manifest.get("doctor"),
                "publish_gate": {
                    key: {
                        "allowed": val.get("allowed") if isinstance(val, dict) else None,
                        "tool_calls": val.get("tool_calls") if isinstance(val, dict) else None,
                        "reply": val.get("reply") if isinstance(val, dict) else None,
                        "error": val.get("error") if isinstance(val, dict) else None,
                    }
                    for key, val in (manifest.get("publish_gate") or {}).items()
                    if key in ("deny", "allow")
                },
            },
            indent=2,
            ensure_ascii=False,
        ))
    else:
        print("")
        print("ReproMinion demo summary")
        for issue in manifest.get("issues", []):
            print(
                f"  {issue.get('issue')}: {issue.get('verdict')} "
                f"(attempts={issue.get('attempts')}, {issue.get('total_latency_s')}s)"
            )
        print(f"  evidence: {Path(manifest.get('demo_dir', 'demo'))}/RUN_MANIFEST.json")
    return 0 if any(i.get("verdict") == "REPRODUCED" for i in manifest.get("issues", [])) else 1


def cmd_publish(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    _maybe_set_home(workspace)
    ref = parse_issue_ref(args.issue, default_repo=args.repo)
    out_root = Path(args.out_root).resolve() if args.out_root else workspace / "out"
    target = out_root / str(ref.number)
    context = ""
    verdict_path = target / "verdict.json"
    if verdict_path.exists():
        try:
            verdict = json.loads(verdict_path.read_text(encoding="utf-8"))
            context = (
                f"Verdict: {verdict.get('verdict')} on {verdict.get('package')}=={verdict.get('version')}. "
                f"Reason: {str(verdict.get('reason'))[:300]}"
            )
        except json.JSONDecodeError:
            context = ""
    info = run_publish_gate(
        workspace, ref, decision=args.decision, context=context, out_dir=target
    )
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        print(
            f"publish gate: decision={info['decision']} tool_calls={info['tool_calls']} "
            f"allowed={info['allowed']} draft={info['draft_path'] or 'none'}"
        )
        print(f"reply: {info['reply']}")
        print(f"approval records: {info['approval_callback_records']}")
    return 0


def cmd_install_skill(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    _maybe_set_home(workspace)
    info = install_skill(workspace, agent_id=args.agent_id)
    info["store_row"] = skill_store_summary(workspace)
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    else:
        print(
            f"skill {info['skill_id']} active hash={info['version_hash']} "
            f"already_admitted={info['already_admitted']} status={info['store_row'].get('status')}"
        )
        for warning in info.get("warnings") or []:
            print(f"  warning: {warning}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .demo import run_doctor

    workspace = _workspace(args)
    _maybe_set_home(workspace)
    target = Path(args.out).resolve() if args.out else workspace / "out" / "diagnostics"
    target.mkdir(parents=True, exist_ok=True)
    summary = run_doctor(workspace, target)
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(
            f"doctor exit={summary.get('exit_code')} checks={summary.get('check_count')} "
            f"counts={summary.get('severity_counts')} ({summary.get('latency_s')}s)"
        )
        for check in summary.get("key_checks") or []:
            print(f"  [{check.get('severity')}] {check.get('id')}: {check.get('summary')}")
        print(f"raw: {target / 'doctor.json'}")
    return 0 if summary.get("exit_code") == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers: dict[str, Callable[[argparse.Namespace], int]] = {
        "reproduce": cmd_reproduce,
        "demo": cmd_demo,
        "publish": cmd_publish,
        "install-skill": cmd_install_skill,
        "doctor": cmd_doctor,
    }
    try:
        return handlers[args.command](args)
    except (IssueFetchError, ValueError, RuntimeError, FileNotFoundError) as exc:
        print(f"reprominion: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
