"""Command line entry point: ``smokejack doctor`` and ``smokejack gate``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .checks import CheckFileError, load_checks
from .redact import Redactor

PKG_ROOT = Path(__file__).resolve().parents[2]


def _find_default(relative: str) -> Path | None:
    for base in (Path.cwd(), PKG_ROOT):
        cand = base / relative
        if cand.exists():
            return cand
    return None


def _provider_note(template: Path | None) -> str:
    """Provider and model of the default agent in the template. Never reads keys."""
    if template is None:
        return ""
    try:
        cfg = json.loads(template.read_text())
        agent = cfg["agents"][cfg.get("default_agent") or next(iter(cfg["agents"]))]
        conn = agent["model_connections"]
        name = next((k for k, v in conn.items() if v.get("default")), next(iter(conn)))
        models = conn[name].get("models") or []
        return f"{conn[name].get('provider', name)} / {models[0] if models else 'default model'}"
    except (OSError, ValueError, KeyError, StopIteration, AttributeError, TypeError):
        return ""


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def cmd_doctor(args: argparse.Namespace) -> int:
    from . import environment
    from .runner import run_step

    checks_path = Path(args.checks) if args.checks else _find_default("checks/openminion.toml")
    if checks_path is None:
        _log("smokejack: no check file found. Pass --checks FILE.")
        return 2
    try:
        checks = load_checks(checks_path)
    except CheckFileError as exc:
        _log(f"smokejack: {exc}")
        return 2
    repo = Path(args.target).resolve()
    if not repo.is_dir():
        _log(f"smokejack: target directory not found: {args.target}")
        return 2

    template_arg = args.home_template or os.environ.get("SMOKEJACK_HOME_TEMPLATE")
    template = Path(template_arg).expanduser() if template_arg else None
    if template is not None and not template.is_file():
        _log(f"smokejack: home template not found: {template}")
        return 2
    if template is None:
        _log("smokejack: no --home-template or SMOKEJACK_HOME_TEMPLATE; steps that need a provider will fail")

    steps = checks.steps
    if args.only:
        wanted = [s.strip() for s in args.only.split(",") if s.strip()]
        unknown = [w for w in wanted if w not in {s.id for s in steps}]
        if unknown:
            _log(f"smokejack: unknown step id(s): {', '.join(unknown)}. Known: {', '.join(s.id for s in steps)}")
            return 2
        steps = [s for s in steps if s.id in wanted]

    out_dir = Path(args.out) if args.out else Path("smokejack-out") / datetime.now().strftime("%Y%m%d-%H%M%S")
    redact = Redactor(path_aliases={str(repo): "<repo>"})
    env = environment.collect(repo, _provider_note(template))
    started = datetime.now(timezone.utc)

    fixed_refs = {k.ref for k in checks.known.values() if k.fixed_by(env["openminion"])}
    results = []
    for step in steps:
        _log(f"[{len(results) + 1}/{len(steps)}] {step.id}: {' '.join(step.command)}")
        r = run_step(step, repo=repo, home_template=template, keep_home=args.keep_homes, fixed_refs=fixed_refs)
        results.append(r)
        _log(f"    {r.status.upper()} in {r.duration_s}s" + "".join(
            f"\n    - {a.description}: {a.observed}" for a in r.failed_assertions))

    failures = [r for r in results if r.status != "pass"]
    to_diagnose = failures
    if args.diagnose is not None:
        wanted = [w.strip() for w in args.diagnose.split(",") if w.strip()]
        to_diagnose = [r for r in failures if r.step.id in wanted]
        missing = [w for w in wanted if w not in {r.step.id for r in failures}]
        if missing:
            _log(f"smokejack: --diagnose names steps that did not fail: {', '.join(missing)}")
    else:
        # a failure the check file already explains needs no model call
        to_diagnose = [r for r in failures if not r.fully_known and not r.step.model_dependent]
        for r in failures:
            if r not in to_diagnose:
                why = ("known " + ", ".join(r.known_refs)) if r.fully_known else "model-dependent"
                _log(f"    {r.step.id}: no diagnosis needed ({why})")
    from .report import build_report, write_report

    # Write the step results now: a diagnosis can take minutes, and it must not be able to lose them.
    first = build_report(checks, results, env=env, outcomes={}, diag_info=None, upstream_history=[],
                         no_model=args.no_model or not to_diagnose, redact=redact, started_at=started)
    write_report(out_dir, first)
    outcomes = {}
    diag_info = None
    upstream_history: list[dict] = []
    if to_diagnose and not args.no_model:
        if template is None:
            _log("smokejack: skipping diagnosis, it needs a provider (--home-template)")
        else:
            from .diagnose import DiagContext, DiagnosisSession
            from .upstream import UpstreamSearch

            upstream = UpstreamSearch(checks.repo, redact=redact.redact) if checks.repo else None
            if upstream is None:
                _log("smokejack: check file has no target.repo, upstream search is off")
            ctx = DiagContext(
                repo=repo,
                results={r.step.id: r for r in results},
                upstream=upstream or _NoUpstream(),
                redact=redact,
                issues_dir=out_dir / "issues",
                env=env,
                target_name=checks.name,
                docs_url=checks.docs_url,
            )
            try:
                with DiagnosisSession(ctx, home_template=template, auto_yes=args.yes,
                                      timeout_s=args.diag_timeout, keep_home=args.keep_homes, depth=args.depth) as session:
                    if args.keep_homes:
                        _log(f"diagnosis home kept: {session.home}")
                    _log(f"diagnosis agent ready (tool exposure: {session.workaround['path']})")
                    for r in to_diagnose:
                        _log(f"diagnosing {r.step.id} ...")
                        outcomes[r.step.id] = session.diagnose(r)
                        o = outcomes[r.step.id]
                        if o.diagnosis is not None and r.known_refs:
                            # the check file already ties this failure to upstream issues; say so
                            urls = [checks.known[x].url for x in r.known_refs]
                            o.diagnosis.upstream_refs = list(dict.fromkeys([*o.diagnosis.upstream_refs, *urls]))
                            o.diagnosis.is_known_upstream = True
                        _log(f"    {'done' if o.diagnosis else 'no diagnosis'} in {o.duration_s}s"
                             + (f" ({o.error})" if o.error else ""))
                    diag_info = {
                        "workaround": session.workaround, "approvals": session.approvals,
                        "auto_approve": args.yes,
                        # on 0.1.4 confirmations arrive as reply text, not through approval_callback
                        "approval_callback_fired": sum(1 for a in session.approvals
                                                       if not a["approval_id"].startswith("reply-")),
                    }
            except Exception as exc:  # a broken diagnosis must not lose the step results
                _log(f"smokejack: diagnosis failed to start: {type(exc).__name__}: {exc}")
                diag_info = {"error": f"{type(exc).__name__}: {exc}"}
            upstream_history = ctx.upstream.history if hasattr(ctx.upstream, "history") else []

    report = build_report(
        checks, results, env=env, outcomes=outcomes, diag_info=diag_info,
        upstream_history=upstream_history, no_model=args.no_model or not to_diagnose, redact=redact, started_at=started,
    )
    md, js = write_report(out_dir, report)
    s = report["summary"]
    kinds = [(st.get("triage") or {}).get("kind") for st in report["steps"]]
    detail = ", ".join(f"{n} {label}" for n, label in
                       ((kinds.count("known"), "known upstream"), (kinds.count("model-dependent"), "model-dependent"),
                        (kinds.count("regression"), "regression"),
                        (kinds.count("policy-confirmation"), "policy confirmation"))
                       if n)
    fixed = kinds.count("fixed")
    print(f"{s['pass']} passed" + (f" ({fixed} with a fix confirmed)" if fixed else "") + f", {s['fail']} failed" + (f" ({detail})" if detail else "")
          + f", {s['error']} could not run")
    print(f"report: {md}")
    print(f"json:   {js}")
    return 0 if not failures else 1


def cmd_compare(args: argparse.Namespace) -> int:
    from .compare import CompareError, load_report, render_markdown

    try:
        text = render_markdown(load_report(args.old), load_report(args.new))
    except CompareError as exc:
        _log(f"smokejack: {exc}")
        return 2
    print(text)
    if args.out:
        Path(args.out).write_text(text)
    return 0


class _NoUpstream:
    history: list[dict] = []

    def search(self, query: str, **_):
        from .upstream import SearchOutcome

        return SearchOutcome(query, [], note="upstream search is off for this target")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="smokejack",
        description="Run a project's documented examples like a new builder would, "
        "and write MCP permission policies for OpenMinion.",
    )
    p.add_argument("--version", action="version", version=f"smokejack {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("doctor", help="run documented examples and report which ones are broken")
    d.add_argument("--target", default=".", help="repository checkout whose examples to run (default: .)")
    d.add_argument("--checks", help="check file (default: checks/openminion.toml)")
    d.add_argument("--home-template", help="agents.json copied into each fresh OPENMINION_HOME "
                   "(or set SMOKEJACK_HOME_TEMPLATE)")
    d.add_argument("--out", help="output directory (default: ./smokejack-out/<timestamp>/)")
    d.add_argument("--only", help="comma-separated step ids to run")
    d.add_argument("--diagnose", metavar="STEP[,STEP...]",
                   help="diagnose only these failed steps (also those the check file already explains)")
    d.add_argument("--depth", choices=("fast", "agent"), default="fast",
                   help="fast: Smokejack reads the evidence, the model judges it (default); "
                   "agent: the model drives read_source/grep_source/search_upstream itself (slow)")
    d.add_argument("--no-model", action="store_true", help="run steps and assertions only, no diagnosis")
    d.add_argument("--yes", action="store_true", help="auto-approve the issue-draft write (for CI and demos)")
    d.add_argument("--diag-timeout", type=int, default=420, help="seconds per diagnosis turn (default: 420)")
    d.add_argument("--keep-homes", action="store_true", help="keep the temporary OPENMINION_HOME dirs")
    d.set_defaults(func=cmd_doctor)

    c = sub.add_parser("compare", help="before/after table for two doctor reports")
    c.add_argument("old", help="report.json of the older run")
    c.add_argument("new", help="report.json of the newer run")
    c.add_argument("--out", help="also write the table to this file")
    c.set_defaults(func=cmd_compare)

    from .gate.cli import add_gate_parser

    add_gate_parser(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        _log("interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
