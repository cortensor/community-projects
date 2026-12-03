"""Command line entry point: ``issue-radar <command>``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .github import GitHubClient, snapshot_from_api
from .store import Store
from .workflow import RadarWorkflow

DEFAULT_CONFIG = os.environ.get("OPENMINION_CONFIG", "config/agents.json")
DEFAULT_DB = os.environ.get("ISSUE_RADAR_DB", "var/issue-radar.db")
DEFAULT_OUT = os.environ.get("ISSUE_RADAR_OUT", "artifacts")


def _model_label(config_path: str) -> str:
    try:
        payload = json.loads(Path(config_path).read_text(encoding="utf-8"))
        provider = payload.get("providers", {}).get("openai", {})
        return str(provider.get("model", "") or os.environ.get("OPENMINION_MODEL", ""))
    except (OSError, json.JSONDecodeError):
        return ""


def _approval_from_env() -> object | None:
    mode = os.environ.get("ISSUE_RADAR_APPROVE", "").strip().lower()
    if mode == "yes":
        return lambda name, payload, reason: True
    return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="issue-radar",
        description="Repeatable issue triage and release notes on the OpenMinion 0.1 SDK.",
    )
    parser.add_argument("--version", action="version", version=f"issue-radar {__version__}")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="OpenMinion agents.json")
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite memory path")
    parser.add_argument("--out", default=DEFAULT_OUT, help="artifact directory")
    sub = parser.add_subparsers(dest="command", required=True)

    triage = sub.add_parser("triage", help="triage open issues that changed since the last run")
    triage.add_argument("--repo", default="openminion/openminion")
    triage.add_argument("--limit", type=int, default=2)
    triage.add_argument("--snapshot", type=Path, default=None, help="use a bundled snapshot")
    triage.add_argument("--fresh-session", action="store_true", help="do not reuse agent memory")
    triage.add_argument("--apply", action="store_true", help="build a reviewed label plan")
    triage.add_argument("--json", action="store_true", help="print the run record as JSON")

    release = sub.add_parser("release-notes", help="draft release notes from merged PRs")
    release.add_argument("--repo", default="openminion/openminion")
    release.add_argument("--version", default="next")
    release.add_argument("--snapshot", type=Path, default=None)

    status = sub.add_parser("status", help="show what memory already knows")
    status.add_argument("--repo", default="openminion/openminion")

    audit = sub.add_parser("audit-duplicate", help="ask the child agent about two issues")
    audit.add_argument("left", type=int)
    audit.add_argument("right", type=int)
    audit.add_argument("--snapshot", type=Path, default=None)

    snap = sub.add_parser("snapshot", help="capture a reproducible issue/PR snapshot")
    snap.add_argument("--repo", default="openminion/openminion")
    snap.add_argument("--issues", type=int, default=12)
    snap.add_argument("--pulls", type=int, default=8)
    snap.add_argument("--out", type=Path, default=Path("examples/snapshot.json"))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = Store(args.db)
    client = GitHubClient(Path("var/cache"))
    model = _model_label(args.config)
    out = Path(args.out)

    if args.command == "snapshot":
        payload = snapshot_from_api(
            client, args.repo, issues=args.issues, pulls=args.pulls
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"wrote {args.out} ({len(payload['issues'])} issues, {len(payload['pulls'])} PRs)")
        return 0

    workflow = RadarWorkflow(
        config_path=args.config,
        repo=getattr(args, "repo", "openminion/openminion"),
        store=store,
        client=client,
        out_dir=out,
        model_label=model,
        session_mode="fresh" if getattr(args, "fresh_session", False) else "repo",
        allow_apply=getattr(args, "apply", False),
        approval=_approval_from_env() if getattr(args, "apply", False) else None,
    )

    if args.command == "triage":
        outcome = workflow.triage(
            limit=args.limit,
            snapshot_path=args.snapshot,
        )
        if args.json:
            print(
                json.dumps(
                    {
                        "run": outcome.run.model_dump(),
                        "decisions": [row.model_dump() for row in outcome.decisions],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(outcome.markdown)
            if outcome.markdown_path:
                print(f"\n[artifacts] {outcome.markdown_path}")
        return 0

    if args.command == "release-notes":
        outcome = workflow.release_notes(version=args.version, snapshot_path=args.snapshot)
        print(outcome.markdown)
        print(f"[artifact] {outcome.path}")
        return 0

    if args.command == "status":
        print(workflow.status())
        return 0

    if args.command == "audit-duplicate":
        verdict = workflow.audit_duplicate(args.left, args.right, snapshot_path=args.snapshot)
        print(verdict.model_dump_json(indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
