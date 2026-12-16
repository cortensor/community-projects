"""Command-line interface for Promise Ledger (sole printing module, UTF-8 stdout)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path

from promise_ledger.ask import ask_streaming
from promise_ledger.attribution import evaluate_attribution
from promise_ledger.board import build_board, flag_all
from promise_ledger.demo_data import corpus_changesets
from promise_ledger.extract import extract_note
from promise_ledger.memory_mirror import MemoryMirror, handover_memory
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.nudge import draft_nudge
from promise_ledger.presets import PRESETS
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.report import (
    render_attribution_markdown,
    render_board_json,
    render_board_markdown,
)
from promise_ledger.runtime import open_runtime
from promise_ledger.store import LedgerStore
from promise_ledger.tools import ToolContext
from promise_ledger.web import WebAppContext, run_ui_server


def _configure_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def _default_corpus_dir() -> Path:
    candidate = Path(__file__).resolve().parents[2] / "examples" / "corpus"
    if candidate.is_dir():
        return candidate
    return Path.cwd() / "examples" / "corpus"


def _run_offline_demo(args: argparse.Namespace) -> int:
    as_of = date.fromisoformat(args.as_of)
    corpus_dir = Path(args.corpus) if args.corpus else _default_corpus_dir()
    notes = load_notes_from_dir(corpus_dir)
    changesets = corpus_changesets()

    with tempfile.TemporaryDirectory(prefix="pl-demo-") as tmp:
        db_path = Path(tmp) / "demo.db"
        with LedgerStore(db_path) as store:
            for note in notes:
                cs = changesets.get(note.note_id)
                if cs is None:
                    continue
                plan = reconcile_changeset(note, cs, store.fold())
                store.apply_plan(
                    note=note,
                    plan=plan,
                    run_id=f"offline-demo-{note.note_id}",
                    provider="offline-replay",
                    model="recorded-changeset",
                    approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
                )
            board = build_board(store.fold(), store.list_ingested_note_ids(), as_of)

    if args.json:
        sys.stdout.write(render_board_json(board))
    else:
        sys.stdout.write(render_board_markdown(board))
    return 0


def _run_ingest(args: argparse.Namespace) -> int:
    notes_dir = Path(args.notes_dir)
    data_dir = Path(args.data_dir)
    db_path = data_dir / f"{args.ledger}.db"
    outbox_dir = Path(args.outbox_dir)
    notes = load_notes_from_dir(notes_dir)
    notes_by_id = {n.note_id: n for n in notes}

    with LedgerStore(db_path) as store:
        with open_runtime(
            args.preset,
            data_dir=data_dir,
            memory_enabled=False,
            model_override=args.model,
        ) as bundle:
            ctx = ToolContext(store=store, notes_by_id=notes_by_id, outbox_dir=outbox_dir)
            for idx, note in enumerate(notes):
                if store.has_note_sha(note.sha256):
                    sys.stdout.write(
                        f"[skip] {note.note_id} already ingested ({note.sha256[:8]})\n"
                    )
                    continue
                if idx > 0 and args.preset != "offline-fake":
                    time.sleep(4.0)
                res = extract_note(bundle, note, ctx, ledger_name=args.ledger)
                now_iso = datetime.now(UTC).isoformat()
                if res.changeset is None:
                    store.record_run_status(
                        run_id=f"run-{note.note_id}",
                        note_id=note.note_id,
                        note_sha256=note.sha256,
                        preset=args.preset,
                        status=res.status,
                        detail=res.error or "no_changeset",
                        created_at=now_iso,
                    )
                    sys.stdout.write(f"[{res.status}] {note.note_id}: {res.error}\n")
                    continue

                meta = res.metadata or {}
                sys.stdout.write(
                    f"[meta] {note.note_id} preset={args.preset} "
                    f"model={meta.get('model', args.model or 'preset-default')} "
                    f"calls={meta.get('llm_calls_count', 'n/a')} "
                    f"in_tokens={meta.get('total_input_tokens_used', 'n/a')} "
                    f"ms={meta.get('turn_duration_ms', 'n/a')}\n"
                )
                plan = reconcile_changeset(note, res.changeset, store.fold())
                accepted = sum(1 for item in plan.items if item.disposition == "accept")
                rejected = sum(1 for item in plan.items if item.disposition == "reject")
                human = sum(1 for item in plan.items if item.disposition == "needs_human")
                sys.stdout.write(
                    f"[plan] {note.note_id} hash={plan.plan_hash} "
                    f"accept={accepted} reject={rejected} needs_human={human}\n"
                )
                for item in plan.items:
                    due_s = item.op.due.isoformat() if item.op.due else "none"
                    sys.stdout.write(
                        f"  - [{item.disposition}:{item.reason}] {item.op.op} "
                        f"{item.resolved_commitment_id or '?'} due={due_s} "
                        f'quote="{item.op.source_quote}"\n'
                    )
                if not args.yes:
                    answer = input(f"Approve plan {plan.plan_hash} for {note.note_id}? [y/N]: ")
                    if answer.strip().lower() not in {"y", "yes"}:
                        sys.stdout.write(f"[aborted] {note.note_id} not persisted.\n")
                        continue
                written = store.apply_plan(
                    note=note,
                    plan=plan,
                    run_id=f"run-{note.note_id}-{plan.plan_hash}",
                    provider=args.preset,
                    model=str(
                        meta.get("model") or args.model or PRESETS[args.preset].default_model
                    ),
                    approved_at=now_iso,
                )
                sys.stdout.write(f"[committed] {note.note_id}: {len(written)} events\n")
    return 0


def _run_board(args: argparse.Namespace) -> int:
    as_of = date.fromisoformat(args.as_of)
    db_path = Path(args.data_dir) / f"{args.ledger}.db"
    with LedgerStore(db_path) as store:
        board = build_board(store.fold(), store.list_ingested_note_ids(), as_of)
    if args.json:
        sys.stdout.write(render_board_json(board))
    else:
        sys.stdout.write(render_board_markdown(board))
    return 0


def _run_nudge(args: argparse.Namespace) -> int:
    as_of = date.fromisoformat(args.as_of)
    data_dir = Path(args.data_dir)
    db_path = data_dir / f"{args.ledger}.db"
    outbox_dir = Path(args.outbox_dir)
    with LedgerStore(db_path) as store:
        items = flag_all(store.fold(), store.list_ingested_note_ids(), as_of)
        target = next((i for i in items if i.commitment_id == args.commitment_id), None)
        if target is None:
            sys.stderr.write(f"Commitment {args.commitment_id!r} is not flagged on the board.\n")
            return 1
        with open_runtime(
            args.preset,
            data_dir=data_dir,
            memory_enabled=False,
            model_override=args.model,
        ) as bundle:
            ctx = ToolContext(store=store, notes_by_id={}, outbox_dir=outbox_dir)
            result = draft_nudge(
                bundle,
                target,
                ctx,
                allow=bool(args.allow),
                ledger_name=args.ledger,
            )
    sys.stdout.write(
        json.dumps(
            {
                "commitment_id": result.commitment_id,
                "approval_events": result.approval_events,
                "outbox_files": result.outbox_files,
                "final_text": result.final_text,
            },
            indent=2,
        )
        + "\n"
    )
    return 0


def _run_ask(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    db_path = data_dir / f"{args.ledger}.db"
    commitments = None
    if db_path.is_file():
        with LedgerStore(db_path) as store:
            commitments = store.fold()
    with open_runtime(
        args.preset,
        data_dir=data_dir,
        memory_enabled=False,
        model_override=args.model,
    ) as bundle:
        res = ask_streaming(
            bundle,
            args.question,
            commitments=commitments,
            ledger_name=args.ledger,
            on_status=lambda msg: sys.stderr.write(f"[status] {msg}\n"),
        )
    sys.stdout.write(res.final_text + "\n")
    return 0


def _run_handover(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    db_path = data_dir / f"{args.ledger}.db"
    with LedgerStore(db_path) as store:
        events = store.list_events()
        with tempfile.TemporaryDirectory(prefix="pl-handover-") as tmp:
            proj_root = Path(tmp)
            with open_runtime(
                args.preset,
                data_dir=proj_root / "src",
                memory_enabled=True,
                model_override=args.model,
            ) as src_bundle:
                MemoryMirror(src_bundle.runtime).sync_from_events(args.ledger, events)
                with open_runtime(
                    args.preset,
                    data_dir=proj_root / "dst",
                    memory_enabled=True,
                    model_override=args.model,
                ) as dst_bundle:
                    report = handover_memory(
                        source_runtime=src_bundle.runtime,
                        target_runtime=dst_bundle.runtime,
                        store=store,
                        ledger_name=args.ledger,
                    )
    sys.stdout.write(
        json.dumps(
            {
                "scope": report.scope,
                "exported_records": report.exported_records,
                "upstream_import_succeeded": report.upstream_import_succeeded,
                "upstream_error": report.upstream_error,
                "rebuilt_from_ledger": report.rebuilt_from_ledger,
                "target_active_count": report.target_active_count,
                "open_count": report.open_count,
                "partial_import_records": report.partial_import_records,
            },
            indent=2,
        )
        + "\n"
    )
    return 0


def _run_attribute(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    db_path = data_dir / f"{args.ledger}.db"
    with LedgerStore(db_path) as store:
        events = store.list_events()
        commitments = store.fold()
        with tempfile.TemporaryDirectory(prefix="pl-attribute-") as tmp:
            with open_runtime(
                args.preset,
                data_dir=Path(tmp),
                memory_enabled=True,
                model_override=args.model,
            ) as recall_bundle:
                rows = evaluate_attribution(
                    recall_bundle,
                    commitments,
                    events,
                    ledger_name=args.ledger,
                    inject_fault=args.inject,
                )
    if args.json:
        sys.stdout.write(
            json.dumps([row.model_dump(mode="json") for row in rows], indent=2) + "\n"
        )
    else:
        sys.stdout.write(render_attribution_markdown(rows))
    return 0


def _run_ui(args: argparse.Namespace) -> int:
    as_of = date.fromisoformat(args.as_of)
    corpus_dir = Path(args.corpus) if args.corpus else _default_corpus_dir()
    ctx = WebAppContext(
        data_dir=Path(args.data_dir),
        outbox_dir=Path(args.outbox_dir),
        corpus_dir=corpus_dir,
        ledger_name=args.ledger,
        default_as_of=as_of,
    )
    return run_ui_server(
        ctx,
        host=args.host,
        port=args.port,
        open_browser=not args.no_open,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="promise-ledger",
        description="Grounded commitment tracking and memory attribution on OpenMinion 0.1.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Run deterministic offline demo on the 4-week corpus.")
    p_demo.add_argument("--as-of", required=True, help="ISO date (e.g. 2026-12-16)")
    p_demo.add_argument("--corpus", default=None, help="Path to Markdown notes directory")
    p_demo.add_argument("--json", action="store_true", help="Output canonical JSON")
    p_demo.set_defaults(func=_run_offline_demo)

    p_ing = sub.add_parser(
        "ingest",
        help="Extract and commit notes using a live OpenMinion preset.",
    )
    p_ing.add_argument("notes_dir", help="Directory containing Markdown meeting notes")
    p_ing.add_argument("--preset", default="gemini", help="Provider preset name")
    p_ing.add_argument("--model", default=None, help="Optional model override")
    p_ing.add_argument("--ledger", default="default", help="Ledger name")
    p_ing.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_ing.add_argument("--outbox-dir", default="outbox", help="Outbox directory")
    p_ing.add_argument(
        "--yes",
        action="store_true",
        help="Approve all grounded plans non-interactively",
    )
    p_ing.set_defaults(func=_run_ingest)

    p_board = sub.add_parser("board", help="Render the commitment board from an existing ledger.")
    p_board.add_argument("--as-of", required=True, help="ISO date (e.g. 2026-12-16)")
    p_board.add_argument("--ledger", default="default", help="Ledger name")
    p_board.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_board.add_argument("--json", action="store_true", help="Output canonical JSON")
    p_board.set_defaults(func=_run_board)

    p_nudge = sub.add_parser(
        "nudge",
        help="Draft an approval-gated nudge for a flagged commitment.",
    )
    p_nudge.add_argument("commitment_id", help="Commitment ID (e.g. c-01)")
    p_nudge.add_argument("--as-of", required=True, help="ISO date")
    p_nudge.add_argument("--preset", default="gemini", help="Provider preset name")
    p_nudge.add_argument("--model", default=None, help="Optional model override")
    p_nudge.add_argument("--ledger", default="default", help="Ledger name")
    p_nudge.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_nudge.add_argument("--outbox-dir", default="outbox", help="Outbox directory")
    p_nudge.add_argument("--allow", action="store_true", help="Allow write_nudge execution")
    p_nudge.set_defaults(func=_run_nudge)

    p_ask = sub.add_parser("ask", help="Run a streaming Q&A turn via APIRuntime.submit_turn.")
    p_ask.add_argument("question", help="Question to ask")
    p_ask.add_argument("--preset", default="gemini", help="Provider preset name")
    p_ask.add_argument("--model", default=None, help="Optional model override")
    p_ask.add_argument("--ledger", default="default", help="Ledger name")
    p_ask.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_ask.set_defaults(func=_run_ask)

    p_hand = sub.add_parser(
        "handover",
        help="Mirror ledger to OpenMinion memory and test cross-runtime handover with fallback.",
    )
    p_hand.add_argument("--preset", default="offline-fake", help="Preset name for isolated roots")
    p_hand.add_argument("--model", default=None, help="Optional model override")
    p_hand.add_argument("--ledger", default="default", help="Ledger name")
    p_hand.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_hand.set_defaults(func=_run_handover)

    p_attr = sub.add_parser("attribute", help="Run three-layer memory attribution check.")
    p_attr.add_argument("--preset", default="gemini", help="Provider preset name")
    p_attr.add_argument("--model", default=None, help="Optional model override")
    p_attr.add_argument("--ledger", default="default", help="Ledger name")
    p_attr.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_attr.add_argument(
        "--inject",
        choices=["skip-supersede"],
        default=None,
        help="Inject a controlled fault to demonstrate layer-2 attribution",
    )
    p_attr.add_argument("--json", action="store_true", help="Output JSON")
    p_attr.set_defaults(func=_run_attribute)

    p_ui = sub.add_parser("ui", help="Launch the lightweight local editorial Web UI.")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind address (default 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=None, help="Port (default PORT env or 8741)")
    p_ui.add_argument("--as-of", default="2026-12-16", help="Default board ISO date")
    p_ui.add_argument("--corpus", default=None, help="Path to Markdown notes directory")
    p_ui.add_argument("--ledger", default="default", help="Ledger name")
    p_ui.add_argument("--data-dir", default=".pl-data", help="Isolated data root")
    p_ui.add_argument("--outbox-dir", default="outbox", help="Outbox directory")
    p_ui.add_argument("--no-open", action="store_true", help="Do not open browser automatically")
    p_ui.set_defaults(func=_run_ui)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
