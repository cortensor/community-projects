"""CLI entrypoint for Cortensor Night Shift."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from openminion import APIRuntime

from night_shift.agent import (
    answer_operator_question,
    generate_morning_report,
    probe_cortensor_trust_layer,
    run_collection_cycle,
)
from night_shift.config import NightShiftConfig
from night_shift.diagnostics import collect_resource_metrics, run_openminion_doctor
from night_shift.endurance import (
    JsonlRunLogger,
    SupervisorConfig,
    build_certification_evidence,
    replay_run_logs,
    run_fault_injection_suite,
    run_supervisor,
)
from night_shift.incidents import request_incident_publication_approval
from night_shift.openminion_ops import (
    fetch_session_timeline,
    run_daily_memory_consolidation,
)
from night_shift.morning_card import send_morning_card
from night_shift.portal_probe import run_portal_probe
from night_shift.status_page import write_status_page
from night_shift.storage import init_db, list_incidents
from night_shift.watch import handle_telegram_command
from night_shift.observability import init_sentry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="night-shift")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("collect", help="Run one network signal collection cycle")

    rep = sub.add_parser("report", help="Generate grounded morning report")
    rep.add_argument("--no-telegram", action="store_true")
    rep.add_argument("--no-model", action="store_true")
    rep.add_argument("--fallback-chain", action="store_true")
    rep.add_argument("--portal-compare", action="store_true")

    doc = sub.add_parser("doctor", help="Run OpenMinion doctor and host resource probe")
    doc.add_argument("--check-turn", action="store_true")

    fi = sub.add_parser("fault-inject", help="Run reproducible fault-injection drills")
    fi.add_argument("--date", default=None)

    sup = sub.add_parser("supervise", help="Run unattended endurance supervisor loop")
    sup.add_argument("--duration-minutes", type=float, default=120.0)
    sup.add_argument("--collect-interval", type=float, default=900.0)
    sup.add_argument("--diag-interval", type=float, default=3600.0)
    sup.add_argument("--max-cycles", type=int, default=0)
    sup.add_argument("--check-turn", action="store_true")
    sup.add_argument("--use-model", action="store_true")
    sup.add_argument("--poll-watch", action="store_true")
    sup.add_argument("--status-out", type=Path, default=None)

    rpl = sub.add_parser("replay", help="Re-derive run summary from runs/<date>/events.jsonl")
    rpl.add_argument("run_dir", type=Path)

    st = sub.add_parser("status-page", help="Render static public status page (docs/status/)")
    st.add_argument("--out", type=Path, default=Path("docs/status"))
    st.add_argument(
        "--automatic-restarts",
        type=int,
        default=None,
        help="systemd NRestarts for the supervisor service, shown as crash restarts",
    )

    wt = sub.add_parser("watch", help="Run a /watch, /unwatch, or /status node command locally")
    wt.add_argument("--chat-id", default="local-operator")
    wt.add_argument("text", nargs="+")

    sub.add_parser("trust-probe", help="Check public Corgent/Bardiel validation endpoints")
    mc = sub.add_parser("morning-card", help="Post today's 24-hour chart card to the channel once, after the report")
    mc.add_argument("--automatic-restarts", type=int, default=None)
    sub.add_parser(
        "portal-probe",
        help="Send the same short request to every Cortensor Portal model and log latency and grounding",
    )
    sub.add_parser("cert-report", help="Render 7-day OpenMinion certification evidence summary")

    tl = sub.add_parser("timeline", help="Inspect OpenMinion session timeline JSON")
    tl.add_argument("session_id")
    tl.add_argument("--limit", type=int, default=50)

    mc = sub.add_parser("consolidate-memory", help="Run one memctl consolidate cycle and log delta")
    mc.add_argument("--session-id", required=True)
    mc.add_argument("--agent-id", default="night-shift")
    mc.add_argument("--force", action="store_true")

    ask_p = sub.add_parser("ask", help="Ask the Night Shift agent a question about stored Cortensor data")
    ask_p.add_argument("question", nargs="+")
    ask_p.add_argument("--no-model", action="store_true")
    ask_p.add_argument("--fallback-chain", action="store_true")

    inc_p = sub.add_parser("incidents", help="List drafted anomaly incidents and their approval status")
    inc_p.add_argument("--status", default=None)

    app_p = sub.add_parser("approve", help="Approve and publish a pending incident through the OpenMinion dangerous-tool gate")
    app_p.add_argument("incident_id")
    app_p.add_argument("--no-model", action="store_true")

    rej_p = sub.add_parser("reject", help="Reject a pending incident so it is never published")
    rej_p.add_argument("incident_id")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    cfg = NightShiftConfig.from_env(root=root)
    init_sentry()
    init_db(cfg.db_path)

    if args.command == "collect":
        res = run_collection_cycle(cfg)
        print(json.dumps([r.__dict__ for r in res], indent=2))
        return 0 if all(r.ok for r in res) else 1

    if args.command == "report":
        runtime = None
        use_chain = args.fallback_chain and not args.no_model
        if not args.no_model and not use_chain:
            cfg_path = cfg.write_openminion_config(home_root=root)
            runtime = APIRuntime.from_config_path(str(cfg_path), home_root=root)
        try:
            outcome = generate_morning_report(
                cfg,
                runtime=runtime,
                send_telegram=not args.no_telegram,
                allow_fallback_on_provider_error=True,
                home_root=root,
                use_fallback_chain=use_chain,
                force_portal_compare=args.portal_compare,
            )
        finally:
            if runtime is not None:
                runtime.close()
        payload = {
            "report_date": outcome.report_date,
            "grounding_ok": outcome.grounding.ok,
            "used_model": outcome.used_model,
            "verifier": outcome.verifier.__dict__ if outcome.verifier else None,
            "telemetry": outcome.telemetry.__dict__ if outcome.telemetry else None,
            "fallback_switches": outcome.fallback_switches,
            "body": outcome.body,
        }
        print(json.dumps(payload, indent=2))
        return 0 if outcome.grounding.ok else 1

    if args.command == "doctor":
        doc_res = run_openminion_doctor(cfg, home_root=root, check_turn=args.check_turn)
        res_metrics = collect_resource_metrics(db_path=cfg.db_path, home_root=root, runs_dir=cfg.runs_dir)
        print(json.dumps({"doctor": doc_res, "resources": res_metrics}, indent=2))
        return 0

    if args.command == "fault-inject":
        logger = JsonlRunLogger(cfg.runs_dir, run_date=args.date, auto_rotate=False)
        # Drills feed made-up readings (a 100-block chain, failing endpoints) through the real
        # collectors; they get their own database so the live history never sees them.
        outcomes = run_fault_injection_suite(
            cfg, run_dir=logger.run_dir, db_path=logger.run_dir / "drills.db"
        )
        print(json.dumps(outcomes, indent=2))
        return 0 if all(o["recovered"] for o in outcomes) else 1

    if args.command == "supervise":
        sup_cfg = SupervisorConfig(
            duration_minutes=args.duration_minutes,
            collect_interval_seconds=args.collect_interval,
            diag_interval_seconds=args.diag_interval,
            max_cycles=args.max_cycles,
            check_turn=args.check_turn,
            use_model_for_reports=args.use_model,
            poll_watch_commands=args.poll_watch,
            status_page_out_dir=(root / args.status_out if args.status_out else None),
        )
        summary = run_supervisor(cfg, sup_cfg=sup_cfg, home_root=root)
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "replay":
        summary = replay_run_logs(args.run_dir, db_path=cfg.db_path)
        print(json.dumps(summary, indent=2))
        return 0

    if args.command == "status-page":
        out_dir = args.out if args.out.is_absolute() else (root / args.out)
        data = write_status_page(
            db_path=cfg.db_path,
            runs_dir=cfg.runs_dir,
            out_dir=out_dir,
            automatic_restarts=args.automatic_restarts,
        )
        print(json.dumps({"ok": True, "out": str(out_dir), "uptime_pct": data["uptime_pct"]}, indent=2))
        return 0

    if args.command == "watch":
        reply = handle_telegram_command(" ".join(args.text), chat_id=args.chat_id, config=cfg)
        print(reply)
        return 0

    if args.command == "morning-card":
        print(json.dumps(send_morning_card(cfg, automatic_restarts=args.automatic_restarts), indent=2))
        return 0

    if args.command == "portal-probe":
        results = run_portal_probe(cfg)
        print(json.dumps([r.__dict__ for r in results], indent=2))
        return 0

    if args.command == "trust-probe":
        finding = probe_cortensor_trust_layer(cfg)
        print(json.dumps(finding, indent=2))
        return 0

    if args.command == "cert-report":
        cert = build_certification_evidence(runs_dir=cfg.runs_dir, db_path=cfg.db_path)
        print(json.dumps(cert, indent=2))
        return 0

    if args.command == "timeline":
        tl_payload = fetch_session_timeline(
            cfg,
            session_id=args.session_id,
            home_root=root,
            limit=args.limit,
        )
        print(json.dumps(tl_payload, indent=2))
        return 0 if tl_payload.get("ok") else 1

    if args.command == "consolidate-memory":
        mc_res = run_daily_memory_consolidation(
            cfg,
            home_root=root,
            db_path=cfg.db_path,
            session_id=args.session_id,
            agent_id=args.agent_id,
            force=args.force,
        )
        print(json.dumps(mc_res, indent=2))
        return 0 if mc_res.get("ok") else 1

    if args.command == "ask":
        runtime = None
        use_chain = args.fallback_chain and not args.no_model
        if not args.no_model and not use_chain:
            cfg_path = cfg.write_openminion_config(home_root=root)
            runtime = APIRuntime.from_config_path(str(cfg_path), home_root=root)
        try:
            outcome = answer_operator_question(
                " ".join(args.question),
                config=cfg,
                db_path=cfg.db_path,
                runtime=runtime,
                home_root=root,
                use_fallback_chain=use_chain,
            )
        finally:
            if runtime is not None:
                runtime.close()
        payload = {
            "question": outcome.question,
            "answer": outcome.answer,
            "used_model": outcome.used_model,
            "grounding_ok": outcome.grounding.ok,
            "session_id": outcome.session_id,
            "telemetry": outcome.telemetry.__dict__ if outcome.telemetry else None,
            "error": outcome.error,
        }
        print(json.dumps(payload, indent=2))
        return 0 if outcome.grounding.ok else 1

    if args.command == "incidents":
        rows = list_incidents(cfg.db_path, status=args.status)
        print(json.dumps(rows, indent=2))
        return 0

    if args.command in {"approve", "reject"}:
        runtime = None
        if args.command == "approve" and not args.no_model:
            cfg_path = cfg.write_openminion_config(home_root=root)
            runtime = APIRuntime.from_config_path(str(cfg_path), home_root=root)
        try:
            res = request_incident_publication_approval(
                cfg,
                args.incident_id,
                db_path=cfg.db_path,
                runtime=runtime,
                approval_callback=lambda *_: (args.command == "approve"),
                home_root=root,
            )
        finally:
            if runtime is not None:
                runtime.close()
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") or args.command == "reject" else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
