"""Command line interface: ingest | ask | bench | selftest | ledger | validate | doctor.

Run ``runbook-router --help`` for the full list. The defaults assume the
repository layout (``runbooks/``, ``bench/``, ``.rr/`` for local state), and
every command works offline unless a real provider is named.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from . import __version__
from .ask import ask, write_run_record
from .bench import DEFAULT_DATASET, EvalDataset, render_summary, run_bench, write_results
from .catalog import load_runbooks
from .evalcheck import load_dataset, validate_dataset
from .ledger import Ledger, ledger_json
from .model import HTTPModel, ModelError, SDKAgentModel, ScriptedModel
from .schemas import Answer
from .sdk import SDKError, SkillSDK
from .sdkrun import sdk_run

DEFAULT_RUNBOOKS = "runbooks"
DEFAULT_STATE = ".rr"


def _root(args: argparse.Namespace) -> Path:
    return Path(args.root).resolve()


def _ledger(args: argparse.Namespace) -> Ledger | None:
    if getattr(args, "no_ledger", False):
        return None
    return Ledger(_root(args) / DEFAULT_STATE / "ledger.db")


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


# --------------------------------------------------------------------------
# ingest
# --------------------------------------------------------------------------
def cmd_ingest(args: argparse.Namespace) -> int:
    root = _root(args)
    directory = (root / args.directory).resolve() if not Path(args.directory).is_absolute() else Path(args.directory)
    documents = load_runbooks(directory)
    sdk = SkillSDK(args.home or root / DEFAULT_STATE / "openminion")
    ledger = Ledger(root / DEFAULT_STATE / "ledger.db")
    from .ingest import ingest_documents

    report = ingest_documents(documents, sdk=sdk, ledger=ledger, force=args.refresh, admit=not args.no_admit)
    ledger.close()
    if args.json:
        _print_json(
            {
                "ok": not report.failures,
                "ingested": [
                    {
                        "skill_id": item.skill_id,
                        "skill_version": item.sdk_version,
                        "content_sha256": item.content_sha256,
                        "action": item.action,
                        "warnings": item.warnings,
                    }
                    for item in report.results
                ],
                "failures": report.failures,
            }
        )
    else:
        print(report.table())
    return 0 if not report.failures else 1


# --------------------------------------------------------------------------
# ask
# --------------------------------------------------------------------------
def _approval_callback(policy: str):
    if policy == "allow":
        return lambda tool_name, arguments, approval_id: True
    if policy == "deny":
        return lambda tool_name, arguments, approval_id: False

    def _ask(tool_name: str, arguments: dict, approval_id: str) -> bool:
        print(f"\n[approval] {tool_name} wants to run with {arguments}")
        answer = input("approve? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return _ask


def _build_model(args: argparse.Namespace, root: Path, run: Any | None, session_id: str) -> Any:
    provider = args.provider
    if provider == "fixture":
        return ScriptedModel()
    if provider == "sdk":
        from .tools import read_only_tools

        if run is None:
            raise SystemExit("sdk provider needs the sdk_run context")
        return SDKAgentModel(
            config_path=run.config_path,
            session_id=session_id,
            output_type=Answer,
            tools=read_only_tools() if not args.no_tools else [],
            approval_callback=_approval_callback(args.approval),
        )
    if provider == "openai":
        model = HTTPModel.from_env(base_url=run.base_url if run else None, model=args.model)
        return model
    raise SystemExit(f"unknown provider {provider!r}")


def cmd_ask(args: argparse.Namespace) -> int:
    root = _root(args)
    directory = root / args.directory
    documents = load_runbooks(directory)
    session_id = args.session or "rr-cli"

    run = None
    context = None
    if args.provider in {"sdk", "openai"}:
        mode = "passthrough" if args.provider == "openai" else "fixture"
        upstream = None
        if args.provider == "openai":
            import os

            upstream = os.environ.get("RR_BASE_URL", "")
            if not upstream:
                raise SystemExit("--provider openai needs RR_BASE_URL (and RR_API_KEY)")
        context = sdk_run(root, mode=mode, upstream=upstream, model=args.model or "fixture-model")
        run = context.__enter__()
        if args.auto_ingest:
            from .ingest import ingest_documents

            ledger = Ledger(root / DEFAULT_STATE / "ledger.db")
            ingest_documents(documents, sdk=run.sdk, ledger=ledger)
            ledger.close()
    try:
        ledger = _ledger(args) if args.provider != "sdk" else Ledger(root / DEFAULT_STATE / "ledger.db")
        model = _build_model(args, root, run, session_id)
        result = ask(
            args.question,
            documents=documents,
            model=model,
            ledger=ledger,
            k=args.k,
            max_chars=args.max_chars,
            session_id=session_id,
            use_guard=not args.no_guard,
        )
        if run is not None:
            result.trace.markers_seen = run.proxy.store.markers()
            result.trace.session_id = session_id
            if args.capture:
                run.proxy.store.dump(args.capture)
        record = write_run_record(result, str(root / args.out)) if args.out else ""
        if ledger is not None:
            ledger.close()

        if args.json:
            payload = result.to_json()
            payload["run_record"] = record
            _print_json(payload)
        else:
            print(result.to_markdown())
            print()
            print(f"route: {[hit.skill_id for hit in result.hits]}")
            if result.trace.refused_by:
                print(f"refused by: {result.trace.refused_by}")
            if result.trace.markers_seen:
                print(f"markers in prompt: {result.trace.markers_seen}")
            if record:
                print(f"run record: {record}")
        return 0 if result.answer.status == "answered" else 2
    finally:
        if context is not None:
            context.__exit__(None, None, None)


# --------------------------------------------------------------------------
# bench
# --------------------------------------------------------------------------
def cmd_bench(args: argparse.Namespace) -> int:
    root = _root(args)
    dataset = EvalDataset.load(root / args.dataset)
    directory = root / args.directory
    conditions = [item.strip() for item in args.conditions.split(",") if item.strip()] if args.conditions else None

    if args.truncation:
        return _run_truncation(args, root)

    context = None
    run = None
    if args.provider in {"sdk", "openai"}:
        upstream = None
        if args.provider == "openai":
            import os

            upstream = os.environ.get("RR_BASE_URL", "")
            if not upstream:
                raise SystemExit("--provider openai needs RR_BASE_URL (and RR_API_KEY)")
        context = sdk_run(
            root,
            mode="passthrough" if args.provider == "openai" else "fixture",
            upstream=upstream,
            model=args.model or "fixture-model",
        )
        run = context.__enter__()
        if args.provider == "sdk":
            from .ingest import ingest_documents

            ledger = Ledger(root / DEFAULT_STATE / "ledger.db")
            ingest_documents(load_runbooks(directory), sdk=run.sdk, ledger=ledger)
            ledger.close()
    try:
        def factory(session_id: str) -> Any:
            if args.provider == "fixture":
                return ScriptedModel()
            if args.provider == "openai":
                # The provider base URL is the local capture proxy, so every request
                # body still lands in the record; the proxy forwards it upstream.
                import os

                model_name = args.model or os.environ.get("RR_MODEL", "")
                return HTTPModel(
                    base_url=run.base_url,
                    model=model_name,
                    api_key=os.environ.get("RR_API_KEY", ""),
                    name=f"openai-compatible:{model_name}",
                )
            from .tools import read_only_tools

            return SDKAgentModel(
                config_path=run.config_path,
                session_id=session_id,
                output_type=Answer,
                tools=read_only_tools(),
                approval_callback=_approval_callback("deny"),
            )

        results = run_bench(
            dataset=dataset,
            runbook_dir=directory,
            model_factory=factory,
            conditions=conditions,
            ledger=None,
            k=args.k,
            max_chars=args.max_chars,
            capture=run.proxy if run else None,
            use_guard=not args.no_guard,
            progress=None if args.quiet else (lambda line: print(line, file=sys.stderr)),
        )
        json_path, md_path = write_results(results, root / args.out)
        print(render_summary(results))
        print(f"results: {json_path}")
        print(f"summary: {md_path}")
        return 0
    finally:
        if context is not None:
            context.__exit__(None, None, None)


def _run_truncation(args: argparse.Namespace, root: Path) -> int:
    """Measure what a capsule budget does to a long runbook's tail."""

    from .capsule import render_capsule

    directory = root / args.truncation
    documents = load_runbooks(directory)
    rows = []
    for document in sorted(documents, key=lambda item: len(item.text)):
        capsule = render_capsule(document, max_chars=args.max_chars)
        tail = "Final verification"
        rows.append(
            {
                "runbook": Path(document.path).name,
                "chars": len(document.text),
                "capsule_chars": capsule.chars_included,
                "truncated": capsule.truncated,
                "end_marker_in_capsule": capsule.marker_end_present,
                "tail_heading_in_capsule": tail in capsule.text,
            }
        )
    payload = {
        "max_chars": args.max_chars,
        "rows": rows,
        "note": "capsule truncation measured locally; the capture proxy confirms the same for a real model request",
    }
    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "truncation.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    width = max(len(row["runbook"]) for row in rows)
    print(f"{'runbook'.ljust(width)}  chars  capsule  truncated  end_marker  tail_heading")
    for row in rows:
        print(
            f"{row['runbook'].ljust(width)}  {row['chars']:5}  {row['capsule_chars']:7}  "
            f"{str(row['truncated']):9}  {str(row['end_marker_in_capsule']):10}  {row['tail_heading_in_capsule']}"
        )
    print(f"results: {path}")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def cmd_selftest(args: argparse.Namespace) -> int:
    root = _root(args)
    failures: list[str] = []
    checks: list[str] = []

    dataset = load_dataset(root / args.dataset)
    documents = load_runbooks(root / args.directory)
    problems = validate_dataset(dataset, documents)
    checks.append(f"dataset: {len(documents)} runbooks, {len(dataset.get('items') or [])} items")
    failures.extend(f"dataset: {problem}" for problem in problems)

    from .bench import EvalDataset, resolve_conditions
    from .bench import run_condition

    eval_dataset = EvalDataset.load(root / args.dataset)
    resolved = resolve_conditions(eval_dataset, documents, only=["s20"])
    outcomes = run_condition(
        name="s20",
        documents=resolved["s20"],
        items=eval_dataset.items_for(
            "s20", {document.name.replace("_", "-").lower() for document in resolved["s20"]}
        ),
        model_factory=lambda _sid: ScriptedModel(),
        k=2,
    )
    passed = sum(1 for outcome in outcomes if outcome.passed)
    checks.append(f"fixture bench s20: {passed}/{len(outcomes)} items passed")
    if passed < len(outcomes):
        failures.append(f"fixture bench: {len(outcomes) - passed} item(s) failed")

    hallucination = [
        outcome.item.id
        for outcome in outcomes
        if outcome.hallucinated
    ]
    checks.append(f"citation validation: {len(hallucination)} hallucinated citation(s)")
    if hallucination:
        failures.append(f"hallucinated citations: {hallucination}")

    ledger_path = root / DEFAULT_STATE / "ledger.db"
    if ledger_path.is_file():
        with Ledger(ledger_path) as ledger:
            drift = [item for item in ledger.drift(documents) if item.changed]
        checks.append(f"ledger: {len(drift)} runbook(s) changed since ingest")
    else:
        checks.append("ledger: not initialised (run `runbook-router ingest ./runbooks`)")

    for line in checks:
        print(f" - {line}")
    if failures:
        print(f"\nSELFTEST FAILED ({len(failures)})")
        for failure in failures:
            print(f" * {failure}")
        return 1
    print("\nSELFTEST OK")
    return 0


# --------------------------------------------------------------------------
# ledger / validate / doctor
# --------------------------------------------------------------------------
def cmd_ledger(args: argparse.Namespace) -> int:
    root = _root(args)
    path = root / DEFAULT_STATE / "ledger.db"
    if not path.is_file():
        print("no ledger yet: run `runbook-router ingest ./runbooks`")
        return 2
    with Ledger(path) as ledger:
        if args.json:
            _print_json(ledger_json(ledger))
        else:
            print(ledger.as_table())
            drift = [item for item in ledger.drift(load_runbooks(root / args.directory)) if item.changed]
            if drift:
                print("")
                print("drift:")
                for item in drift:
                    print(f" - {item.describe()}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    root = _root(args)
    dataset = load_dataset(root / args.dataset)
    documents = load_runbooks(root / args.directory)
    problems = validate_dataset(dataset, documents)
    if problems:
        print(f"FAIL: {len(problems)} problem(s)")
        for problem in problems:
            print(f" - {problem}")
        return 1
    print(
        f"OK: dataset matches runbooks ({len(documents)} runbooks, "
        f"{len(dataset.get('items') or [])} items)"
    )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    root = _root(args)
    sdk = SkillSDK(args.home or root / DEFAULT_STATE / "openminion")
    kwargs = ["doctor", "--json"]
    if args.check_turn:
        kwargs.extend(["--check-turn", "--message", args.message])
    payload = sdk.run(*kwargs, check=False)
    _print_json(payload)
    return 0 if payload.get("ok", True) else 1


# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="runbook-router",
        description="Cited answers from team runbooks, or an honest refusal.",
    )
    parser.add_argument("--version", action="version", version=f"runbook-router {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=".", help="project root (default: cwd)")
    common.add_argument("--directory", default=DEFAULT_RUNBOOKS, help="runbook directory")
    common.add_argument("--dataset", default=str(DEFAULT_DATASET), help="evaluation dataset json")

    ingest = sub.add_parser("ingest", parents=[common], help="ingest runbooks as OpenMinion skills")
    ingest.add_argument("directory", nargs="?", default=DEFAULT_RUNBOOKS)
    ingest.add_argument("--refresh", action="store_true", help="re-ingest even when the file hash is unchanged")
    ingest.add_argument("--no-admit", action="store_true", help="leave the version as a draft")
    ingest.add_argument("--home", default=None, help="OpenMinion home (default: .rr/openminion)")
    ingest.add_argument("--json", action="store_true")
    ingest.set_defaults(func=cmd_ingest)

    ask_cmd = sub.add_parser("ask", parents=[common], help="answer one question")
    ask_cmd.add_argument("question")
    ask_cmd.add_argument("--provider", default="fixture", choices=["fixture", "sdk", "openai"])
    ask_cmd.add_argument("--model", default=None)
    ask_cmd.add_argument("--k", type=int, default=2)
    ask_cmd.add_argument("--max-chars", type=int, default=6000)
    ask_cmd.add_argument("--session", default="")
    ask_cmd.add_argument("--approval", default="deny", choices=["deny", "allow", "ask"])
    ask_cmd.add_argument("--no-tools", action="store_true")
    ask_cmd.add_argument("--no-guard", action="store_true", help="disable the policy refusal layer")
    ask_cmd.add_argument("--no-ledger", action="store_true")
    ask_cmd.add_argument("--auto-ingest", action="store_true", default=True)
    ask_cmd.add_argument("--out", default="runs")
    ask_cmd.add_argument("--capture", default="", help="write the captured request bodies to this jsonl")
    ask_cmd.add_argument("--json", action="store_true")
    ask_cmd.set_defaults(func=cmd_ask)

    bench = sub.add_parser("bench", parents=[common], help="run the fixed evaluation set")
    bench.add_argument("--conditions", default="s3,s8,s20")
    bench.add_argument("--provider", default="fixture", choices=["fixture", "sdk", "openai"])
    bench.add_argument("--model", default=None, help="provider model id (openai provider)")
    bench.add_argument("--k", type=int, default=2)
    bench.add_argument("--max-chars", type=int, default=6000)
    bench.add_argument("--no-guard", action="store_true")
    bench.add_argument("--out", default="bench/results")
    bench.add_argument("--truncation", default="", help="measure capsule truncation over this runbook dir")
    bench.add_argument("--quiet", action="store_true")
    bench.set_defaults(func=cmd_bench)

    selftest = sub.add_parser("selftest", parents=[common], help="offline checks: dataset, validator, bench")
    selftest.set_defaults(func=cmd_selftest)

    ledger = sub.add_parser("ledger", parents=[common], help="show file <-> skill <-> version")
    ledger.add_argument("--json", action="store_true")
    ledger.set_defaults(func=cmd_ledger)

    validate = sub.add_parser("validate", parents=[common], help="check dataset vs runbooks")
    validate.set_defaults(func=cmd_validate)

    doctor = sub.add_parser("doctor", parents=[common], help="openminion doctor passthrough")
    doctor.add_argument("--check-turn", action="store_true")
    doctor.add_argument("--message", default="doctor ping")
    doctor.add_argument("--home", default=None)
    doctor.set_defaults(func=cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (SDKError, ModelError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
