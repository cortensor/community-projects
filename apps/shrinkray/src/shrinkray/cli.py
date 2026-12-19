"""shrinkray command-line interface.

    shrinkray record   -- run the over-provisioned workflow, capture policy.db + trace
    shrinkray compile  -- synthesize the least-privilege candidate config
    shrinkray verify   -- replay through OpenMinion's real PolicyCtl, render scorecard
    shrinkray analyze  -- produce the grounded model narrative (evidence only)
    shrinkray apply    -- write the hardened config behind the approval gate
    shrinkray demo     -- the full loop end-to-end
    shrinkray ui       -- launch the local policy workbench in a browser
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec

from shrinkray.compiler import ToolRiskInfo, compile_policy
from shrinkray.config_io import load_json_config, validate_with_openminion
from shrinkray.replay import (
    build_risk_registry,
    check_monotonic,
    evaluate_verdicts,
    load_candidate_action_policy,
    run_replay,
)
from shrinkray.report import build_scorecard, render_console, render_json, render_markdown
from shrinkray.sample_tools import ALL_TOOLS
from shrinkray.trace import aggregate_observations, build_invocations, read_policy_db, read_trace_jsonl


def demo_inventory() -> list[ToolRiskInfo]:
    """Derive demo inventory risk specs through OpenMinion's real deriver."""
    inventory: list[ToolRiskInfo] = []
    for tool_obj in ALL_TOOLS:
        decl = getattr(tool_obj, "tool_decl", tool_obj)
        name = str(getattr(decl, "name", getattr(tool_obj, "__name__", "tool")))
        spec = derive_tool_risk_spec(tool_name=name, tool=decl)
        inventory.append(ToolRiskInfo(name, spec.risk_class, spec.to_dict()))
    return inventory


def _load_inventory(args) -> list[ToolRiskInfo]:
    if getattr(args, "inventory", None):
        payload = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
        return [ToolRiskInfo(str(name), str(risk)) for name, risk in payload.items()]
    return demo_inventory()


def _load_observed(args):
    records = read_policy_db(args.policy_db, session_id=getattr(args, "session", None))
    trace_rows = read_trace_jsonl(args.trace) if getattr(args, "trace", None) else []
    invocations = build_invocations(
        records, trace_rows, session_id=getattr(args, "session", None)
    )
    return aggregate_observations(invocations), invocations, records


def cmd_record(args) -> int:
    from shrinkray.agents import run_recorder

    db_path = Path(args.policy_db).resolve()
    if db_path.parent.name == "policy":
        os.environ["OPENMINION_DATA_ROOT"] = str(db_path.parent.parent)
    if getattr(args, "workspace", None):
        os.environ["SHRINKRAY_SAMPLE_ROOT"] = str(Path(args.workspace).resolve())

    result = run_recorder(
        config_path=args.config,
        trace_path=Path(args.trace),
        policy_db=Path(args.policy_db),
        session_id=args.session,
        on_event=lambda msg: print(f"  {msg}"),
    )
    print(f"session: {result.session_id}")
    for turn in result.turns:
        print(f"  [{turn.get('step')}] run_state={turn.get('run_state')} tools={turn.get('tool_calls')}")
    if result.errors:
        print("errors:")
        for error in result.errors:
            print(f"  - {error}")
        return 1
    audit = Path(os.environ.get("SHRINKRAY_SAMPLE_ROOT", "fixtures/sample_repo")) / result.audit_path
    print(f"audit written: {audit.exists()} ({audit})")
    return 0


def cmd_compile(args) -> int:
    inventory = _load_inventory(args)
    observed, _invocations, _records = _load_observed(args)
    if not observed:
        print("no policy decisions found in policy.db — run `shrinkray record` first", file=sys.stderr)
        return 1
    base = load_json_config(args.config)
    try:
        result = compile_policy(
            base_config=base,
            inventory=inventory,
            observed=observed,
            agent_id=args.agent_id,
            strict_reads=args.strict_reads,
        )
        validate_with_openminion(result.candidate)
    except Exception as exc:  # noqa: BLE001
        print(f"compile failed: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    from shrinkray.config_io import render_json as render_config_json

    out.write_text(render_config_json(result.candidate), encoding="utf-8")
    print(f"candidate written: {out}")
    print(f"rules: {len(result.rules)} ({result.stats['auto']} auto / {result.stats['ask']} ask / {result.stats['block']} block)")
    for item in result.rationale:
        print(f"  - {item}")
    for warning in result.warnings:
        print(f"  warning: {warning}")
    return 0


def cmd_verify(args) -> int:
    inventory = _load_inventory(args)
    observed, invocations, _records = _load_observed(args)
    candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    try:
        validate_with_openminion(candidate)
    except Exception as exc:  # noqa: BLE001
        print(f"candidate rejected by OpenMinion: {exc}", file=sys.stderr)
        return 1
    base = load_json_config(args.config) if args.config else {}
    report = run_replay(candidate, inventory, invocations, agent_id=args.agent_id)
    registry = build_risk_registry(inventory, invocations)
    base_verdicts = evaluate_verdicts(base, inventory, registry, agent_id=args.agent_id)
    candidate_verdicts = evaluate_verdicts(candidate, inventory, registry, agent_id=args.agent_id)
    monotonic_violations = check_monotonic(base, candidate, registry, inventory, args.agent_id)

    candidate_policy = load_candidate_action_policy(candidate, agent_id=args.agent_id)
    base_policy = load_candidate_action_policy(base, agent_id=args.agent_id)
    candidate_rules = [
        {
            "match": {"tool_name": rule.match.tool_name, "min_risk_class": rule.match.min_risk_class},
            "mode": rule.mode,
        }
        for rule in candidate_policy.rules
    ]
    warnings = []
    if report.args_unmatched:
        warnings.append(f"{report.args_unmatched} invocation(s) lacked correlated arguments")
    warnings.extend(f"monotonicity violation: {item}" for item in monotonic_violations)
    scorecard = build_scorecard(
        base_verdicts,
        candidate_verdicts,
        report,
        candidate_rules,
        warnings,
        base_rule_count=len(base_policy.rules),
        candidate_rule_count=len(candidate_policy.rules),
    )
    print(render_console(scorecard))
    if args.report_md:
        report_md = Path(args.report_md)
        report_md.parent.mkdir(parents=True, exist_ok=True)
        report_md.write_text(render_markdown(scorecard), encoding="utf-8")
        print(f"scorecard: {args.report_md}")
    if args.report_json:
        report_json = Path(args.report_json)
        report_json.parent.mkdir(parents=True, exist_ok=True)
        report_json.write_text(render_json(scorecard), encoding="utf-8")

    unmatched = report.args_unmatched > 0 and not args.allow_unmatched_args
    failed = (
        bool(report.failures)
        or not report.compat_rows
        or bool(monotonic_violations)
        or unmatched
    )
    if unmatched:
        print(
            f"incomplete replay evidence: {report.args_unmatched} invocation(s) lacked correlated arguments; "
            "pass --trace or --allow-unmatched-args",
            file=sys.stderr,
        )
    if not report.compat_rows:
        print("empty compatibility evidence", file=sys.stderr)
    return 1 if failed else 0


def cmd_analyze(args) -> int:
    from shrinkray.agents import run_analyzer

    inventory = _load_inventory(args)
    observed, invocations, records = _load_observed(args)
    candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    rules = candidate.get("action_policy", {}).get("rules", [])
    if args.agent_id:
        rules = (
            candidate.get("agents", {})
            .get(args.agent_id, {})
            .get("action_policy", {})
            .get("rules", rules)
        )
    trace_payload = {
        "ledger_rows": len(records),
        "logical_invocations": len(invocations),
        "distinct_tools": len({item.key for item in invocations}),
        "invocations": [
            {
                "tool": item.tool,
                "method": item.method,
                "key": item.key,
                "invocation_id": item.invocation_id,
                "decisions": item.decisions,
                "final_decision": item.final_decision,
                "reason_codes": item.reason_codes,
                "risk_spec": item.risk_spec,
                "args": item.args,
                "args_matched": item.args_matched,
            }
            for item in invocations
        ],
    }
    valid_names = sorted({info.name for info in inventory} | {obs.key for obs in observed})
    result = run_analyzer(
        config_path=args.config,
        trace_json=json.dumps(trace_payload, indent=2, sort_keys=True),
        rules_json=json.dumps(rules, indent=2, sort_keys=True),
        valid_tool_names=valid_names,
        agent_id=args.agent_id,
        on_event=lambda msg: print(f"  {msg}"),
    )
    payload = {
        "grounded": result.grounded,
        "missing_citations": result.missing_citations,
        "repair_used": result.repair_used,
        "errors": result.errors,
        "output": result.output.model_dump() if result.output else None,
    }
    out = Path(getattr(args, "analysis_out", "demo/analysis.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"analysis written: {out} grounded={result.grounded}")
    for error in result.errors:
        print(f"  error: {error}")
    return 1 if result.errors or not result.grounded else 0


def cmd_apply(args) -> int:
    from shrinkray.agents import run_publisher

    approve = True if args.yes else (False if args.deny_demo else None)
    outcome = run_publisher(
        config_path=args.config,
        candidate_path=Path(args.candidate),
        approve=approve,
        agent_id=args.agent_id,
        on_event=lambda msg: print(f"  {msg}"),
    )
    print(
        f"written={outcome['written']} approved={outcome['approved']} denied={outcome['denied']} "
        f"callback_fired={outcome['callback_fired']} target_unchanged={outcome['target_unchanged']}"
    )
    for error in outcome["errors"]:
        print(f"  error: {error}")
    if args.yes:
        return 0 if outcome["written"] else 1
    if args.deny_demo:
        return 0 if (
            outcome["callback_fired"] and outcome["denied"] and outcome["target_unchanged"]
        ) else 1
    return 0 if outcome["written"] or (outcome["denied"] and outcome["target_unchanged"]) else 1


def cmd_demo(args) -> int:
    if not args.session:
        args.session = f"shrinkray-rec-{uuid.uuid4().hex[:8]}"
    print("== stage 1/5: record ==")
    rc = cmd_record(args)
    if rc != 0:
        print("record stage failed", file=sys.stderr)
        return rc
    print("\n== stage 2/5: compile ==")
    rc = cmd_compile(args)
    if rc != 0:
        return rc
    print("\n== stage 3/5: verify ==")
    rc = cmd_verify(args)
    if rc != 0:
        print("verify stage failed", file=sys.stderr)
        return rc
    print("\n== stage 4/5: analyze (non-fatal evidence) ==")
    analyze_rc = cmd_analyze(args)
    print(f"analysis grounded status rc={analyze_rc}")
    print("\n== stage 5/5: apply (deny run, then approve run) ==")
    args_deny = argparse.Namespace(**{**vars(args), "yes": False, "deny_demo": True})
    print("-- deny run --")
    rc = cmd_apply(args_deny)
    if rc != 0:
        print("deny run failed", file=sys.stderr)
        return rc
    args_yes = argparse.Namespace(**{**vars(args), "yes": True, "deny_demo": False})
    print("-- approve run --")
    rc = cmd_apply(args_yes)
    print("\ndemo complete")
    return rc


def cmd_ui(args) -> int:
    """Launch the local policy workbench in a browser."""
    from shrinkray.web import WorkbenchContext, create_server

    context = WorkbenchContext(
        config_path=Path(args.config),
        policy_db=Path(args.policy_db),
        trace_path=Path(args.trace),
        candidate_path=Path(args.candidate),
        report_md=Path(args.report_md),
        report_json=Path(args.report_json),
        analysis_out=Path(args.analysis_out),
        workspace=Path(args.workspace or "fixtures/sample_repo"),
        session_id=args.session,
        agent_id=args.agent_id,
        inventory_path=Path(args.inventory) if args.inventory else None,
        strict_reads=args.strict_reads,
    )
    server = create_server(context, host=args.host, port=args.port)
    print(f"shrinkray workbench listening at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down workbench")
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default="demo/agents.json", help="agents.json path")
    common.add_argument("--policy-db", default="demo/data/policy/policy.db", help="policy.db path")
    common.add_argument("--trace", default="demo/trace.jsonl", help="shrinkray trace.jsonl path")
    common.add_argument("--inventory", default=None, help="JSON map of tool -> risk class")
    common.add_argument("--agent-id", default=None, help="scope hardened policy to agents.<id>")
    common.add_argument("--session", default=None, help="filter policy.db rows by session_id")
    common.add_argument("--workspace", default=None, help="sample workspace root")
    common.add_argument("--strict-reads", action="store_true", help="block unobserved read tools too")
    common.add_argument(
        "--allow-unmatched-args",
        action="store_true",
        help="allow verify to pass when invocation arguments are not correlated",
    )
    common.add_argument("--out", default="demo/candidate.json", help="candidate output path")
    common.add_argument("--candidate", default="demo/candidate.json", help="candidate input path")
    common.add_argument("--report-md", default="demo/report.md")
    common.add_argument("--report-json", default="demo/report.json")
    common.add_argument("--analysis-out", default="demo/analysis.json")
    common.add_argument("--yes", action="store_true", help="auto-approve the apply step")
    common.add_argument("--deny-demo", action="store_true", help="auto-deny the apply step")
    common.add_argument("--host", default="127.0.0.1", help="bind host for shrinkray ui")
    common.add_argument("--port", type=int, default=8765, help="bind port for shrinkray ui")

    parser = argparse.ArgumentParser(prog="shrinkray", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn in (
        ("record", cmd_record),
        ("compile", cmd_compile),
        ("verify", cmd_verify),
        ("analyze", cmd_analyze),
        ("apply", cmd_apply),
        ("demo", cmd_demo),
        ("ui", cmd_ui),
    ):
        sub.add_parser(name, parents=[common], help=((fn.__doc__ or name).strip().splitlines() or [name])[0])
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "record": cmd_record,
        "compile": cmd_compile,
        "verify": cmd_verify,
        "analyze": cmd_analyze,
        "apply": cmd_apply,
        "demo": cmd_demo,
        "ui": cmd_ui,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
