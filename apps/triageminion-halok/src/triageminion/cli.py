"""Command-line entry point for TriageMinion."""

from __future__ import annotations

import argparse
from pathlib import Path

from .classifier import DeterministicSmokeClassifier, OpenMinionClassifier
from .workflow import TriageWorkflow, dump_summary


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def build_workflow(args: argparse.Namespace) -> TriageWorkflow:
    root = Path(args.root).resolve() if args.root else _project_root()
    data = root / "data"
    classifier_name = getattr(args, "classifier", "sdk")
    if classifier_name == "smoke":
        classifier = DeterministicSmokeClassifier()
    else:
        classifier = OpenMinionClassifier(
            agent_id=getattr(args, "agent_id", None),
            config_path=getattr(args, "config", None),
        )
    return TriageWorkflow(
        inbox_dir=data / "inbox",
        pending_dir=data / "pending",
        outbox_dir=data / "outbox",
        memory_path=data / "memory" / "triage_memory.json",
        quarantine_dir=data / "quarantine",
        classifier=classifier,
    )


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="Project root (default: auto)")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Scan inbox and stage/approve proposals")
    scan.add_argument("--classifier", choices=("sdk", "smoke"), default="sdk")
    scan.add_argument("--agent-id", default=None)
    scan.add_argument("--config", default=None, help="Path to OpenMinion agents.json")
    scan.add_argument("--approve-all", action="store_true")
    scan.add_argument("--approve", action="append", default=[], metavar="ISSUE_ID")
    scan.add_argument("--reject", action="append", default=[], metavar="ISSUE_ID")

    rescan = sub.add_parser(
        "rescan", help="Scheduled re-scan; stages new proposals only"
    )
    rescan.add_argument("--classifier", choices=("sdk", "smoke"), default="sdk")
    rescan.add_argument("--agent-id", default=None)
    rescan.add_argument("--config", default=None)

    approve = sub.add_parser("approve", help="Approve one pending proposal")
    approve.add_argument("issue_id")

    reject = sub.add_parser("reject", help="Reject one pending proposal")
    reject.add_argument("issue_id")

    sub.add_parser("export-memory", help="Export finalized memory as a MemoryBundle")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    workflow = build_workflow(args)

    if args.command == "scan":
        summary = workflow.scan(
            approve_all=args.approve_all,
            approve_ids=args.approve,
            reject_ids=args.reject,
        )
        print(dump_summary(summary))
    elif args.command == "rescan":
        print(dump_summary(workflow.rescan()))
    elif args.command == "approve":
        record = workflow.finalize_from_pending(args.issue_id, approve=True)
        print(record.model_dump_json(indent=2))
    elif args.command == "reject":
        record = workflow.finalize_from_pending(args.issue_id, approve=False)
        print(record.model_dump_json(indent=2))
    elif args.command == "export-memory":
        root = Path(args.root).resolve() if args.root else _project_root()
        path = workflow.memory.export_bundle(
            root / "data" / "memory" / "memory-bundle.json"
        )
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
