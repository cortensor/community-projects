"""MinionProbe Typer CLI — diagnose, regression-test, and safely patch OpenMinion 0.1 projects."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from functools import wraps
from pathlib import Path
from typing import Any, Optional

import typer
import yaml
from rich.console import Console
from rich.text import Text

from minionprobe import __version__
from minionprobe.config import load_provider_settings
from minionprobe.inspector import inspect_environment, inspect_openminion_project
from minionprobe.reporting import (
    regression_report_to_markdown,
    render_demo_header,
    render_demo_summary,
    render_diagnostic_report,
    render_patch_result,
    render_regression_report,
    render_step_header,
    write_report_file,
)

app = typer.Typer(
    name="minionprobe",
    pretty_exceptions_show_locals=False,
    help=(
        "Local-first diagnostic, regression-testing, and human-approved patching CLI agent "
        "built on the OpenMinion 0.1 Python SDK."
    ),
    no_args_is_help=True,
)
console = Console()


def _resolve_settings(
    *,
    env_file: Optional[Path],
    provider: Optional[str],
    model: Optional[str],
    base_url: Optional[str],
    mock: bool,
):
    if mock:
        return None
    settings = load_provider_settings(
        env_file=env_file,
        provider_override=provider,
        model_override=model,
        base_url_override=base_url,
    )

    if settings.timeout_seconds <= 0:
        raise ValueError("Timeout must be positive.")
    if settings.provider == "openai" and settings.api_key in ("", "your-api-key-here"):
        raise ValueError("Set OPENAI_API_KEY for live requests, or use --mock.")
    return settings


def _checked(command):
    @wraps(command)
    def run(*args, **kwargs):
        try:
            return command(*args, **kwargs)
        except (ValueError, OSError, yaml.YAMLError) as exc:
            console.print(Text(f"Error: {exc}", style="red"))
            raise typer.Exit(2) from None

    return run


def _target(path: Path) -> Path:
    root = path.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Target directory not found: {root}")
    return root


def _resource(name: str) -> Path:
    package = Path(__file__).resolve().parent
    installed = package / name
    return installed if installed.exists() else package.parents[1] / name


def _suite(path: Path | None, mock: bool):
    from minionprobe.runner import check_suite, load_regression_suite

    path = path or _resource(
        "suites/default_regression.yaml" if mock else "suites/live_model_regression.yaml"
    )
    if not path.is_file():
        raise ValueError(f"Missing suite: {path}")
    suite = load_regression_suite(path)
    check_suite(suite, mock)
    return path, suite


def _interactive_approval(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
    console.print(Text(f"{tool_name} · {approval_id}\n{json.dumps(args, indent=2)}"))
    try:
        return typer.confirm("Approve this write operation?", default=False)
    except (EOFError, typer.Abort, KeyboardInterrupt):
        return False


@app.command()
def version() -> None:
    """Show MinionProbe, OpenMinion SDK, and Python runtime versions."""
    info = inspect_environment()
    console.print(
        f"MinionProbe [bold]{__version__}[/bold] · "
        f"OpenMinion [bold]{info.openminion_version}[/bold] · "
        f"Python [bold]{info.python_version}[/bold] ({info.platform})"
    )
    for note in info.notes:
        console.print(f"[dim]Note: {note}[/dim]")


@app.command()
@_checked
def diagnose(
    project_dir: Path = typer.Argument(
        Path("."),
        help="Path to the target OpenMinion project directory.",
    ),
    mock: bool = typer.Option(
        False,
        "--mock",
        help="Use MinionProbe's local deterministic OpenAI-compatible mock server (no API key needed).",
    ),
    static_only: bool = typer.Option(
        False,
        "--static-only",
        help="Run only fast read-only local diagnostics without booting an LLM Agent turn.",
    ),
    provider: Optional[str] = typer.Option(
        None, "--provider", help="Override provider (openai, ollama, cortensor, echo)."
    ),
    model: Optional[str] = typer.Option(None, "--model", help="Override model name."),
    base_url: Optional[str] = typer.Option(None, "--base-url", help="Override provider base URL."),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Path to .env file."),
    output: Optional[Path] = typer.Option(
        None, "--output", help="Write JSON diagnostic report to this path."
    ),
    trace: Optional[Path] = typer.Option(
        None, "--trace", help="Write JSONL execution trace to this path."
    ),
) -> None:
    """Audit an OpenMinion 0.1 project using read-only diagnostic tools (no side effects)."""
    from minionprobe.runtime import validate_outputs

    project_dir = _target(project_dir)
    validate_outputs(project_dir, output, trace)
    if static_only:
        report = inspect_openminion_project(project_dir)
        render_diagnostic_report(console, report)
        if output is not None:
            write_report_file(output, report.model_dump_json(indent=2))
            console.print(f"[dim]Report written to {output}[/dim]")
        return

    from minionprobe.agent import run_agent_diagnosis
    from minionprobe.runtime import JsonlTraceWriter, open_probe_runtime

    settings = _resolve_settings(
        env_file=env_file,
        provider=provider,
        model=model,
        base_url=base_url,
        mock=mock,
    )
    trace_writer = JsonlTraceWriter(trace) if trace is not None else None

    console.print(Text(f"Model: {settings.model if settings else 'local mock'}"))
    with open_probe_runtime(settings=settings, use_mock=mock) as managed:
        report, agent_output, turn_meta = run_agent_diagnosis(
            managed=managed,
            target_project=project_dir,
            trace=trace_writer,
        )

    render_diagnostic_report(console, report, agent_output=agent_output, turn_meta=turn_meta)
    if output is not None:
        combined = {
            "diagnostic_report": report.model_dump(),
            "agent_diagnosis": agent_output.model_dump(),
            "turn_meta": turn_meta,
        }
        write_report_file(output, json.dumps(combined, indent=2))
        console.print(f"[dim]Report written to {output}[/dim]")


@app.command()
@_checked
def regress(
    suite_path: Optional[Path] = typer.Argument(
        None,
        help="Path to YAML regression suite definition.",
    ),
    target_project: Optional[Path] = typer.Option(
        None,
        "--target",
        help="Target OpenMinion project path substituted for {{TARGET_PROJECT}} in scenarios.",
    ),
    mock: bool = typer.Option(
        False,
        "--mock",
        help="Run against local deterministic OpenAI-compatible mock server (no API key needed).",
    ),
    provider: Optional[str] = typer.Option(None, "--provider", help="Override provider."),
    model: Optional[str] = typer.Option(None, "--model", help="Override model name."),
    base_url: Optional[str] = typer.Option(None, "--base-url", help="Override provider base URL."),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Path to .env file."),
    report_md: Optional[Path] = typer.Option(
        Path("reports/regression_report.md"),
        "--report-md",
        help="Path to write Markdown regression report.",
    ),
    report_json: Optional[Path] = typer.Option(
        Path("reports/regression_report.json"),
        "--report-json",
        help="Path to write JSON regression report.",
    ),
    trace: Optional[Path] = typer.Option(
        Path("reports/regression_trace.jsonl"),
        "--trace",
        help="Path to write JSONL execution trace.",
    ),
) -> None:
    """Run a repeatable YAML regression suite through OpenMinion 0.1 durable sessions."""
    from minionprobe.runner import run_regression_suite
    from minionprobe.runtime import open_probe_runtime, validate_outputs

    suite_path, suite = _suite(suite_path, mock)
    target_project = _target(target_project or Path(suite.target_project or "."))
    validate_outputs(target_project, trace, report_json, report_md, sources=(suite_path,))
    settings = _resolve_settings(
        env_file=env_file,
        provider=provider,
        model=model,
        base_url=base_url,
        mock=mock,
    )

    with open_probe_runtime(settings=settings, use_mock=mock, action_policy_mode="ask") as managed:
        report = run_regression_suite(
            managed=managed,
            suite=suite,
            target_project=target_project,
            trace_path=trace,
        )

    render_regression_report(console, report)
    if report_md is not None:
        write_report_file(report_md, regression_report_to_markdown(report))
        console.print(f"[dim]Markdown report: {report_md}[/dim]")
    if report_json is not None:
        write_report_file(report_json, report.model_dump_json(indent=2))
        console.print(f"[dim]JSON report: {report_json}[/dim]")

    if report.failed_cases > 0:
        raise typer.Exit(code=1)


@app.command()
@_checked
def patch(
    project_dir: Path = typer.Argument(
        ...,
        help="Target OpenMinion project directory to diagnose and safely patch.",
    ),
    mock: bool = typer.Option(
        False,
        "--mock",
        help="Use local deterministic OpenAI-compatible mock server.",
    ),
    approve: bool = typer.Option(
        False,
        "--approve",
        help="Programmatically approve the WRITE_SAFE tool confirmation (for demos/CI).",
    ),
    reject: bool = typer.Option(
        False,
        "--reject",
        help="Programmatically reject the WRITE_SAFE tool confirmation (demonstrates safe no-op).",
    ),
    provider: Optional[str] = typer.Option(None, "--provider", help="Override provider."),
    model: Optional[str] = typer.Option(None, "--model", help="Override model name."),
    base_url: Optional[str] = typer.Option(None, "--base-url", help="Override provider base URL."),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Path to .env file."),
    trace: Optional[Path] = typer.Option(None, "--trace", help="Write JSONL execution trace."),
) -> None:
    """Propose and apply a guarded WRITE_SAFE patch through OpenMinion's ActionPolicy gate."""
    from minionprobe.runtime import JsonlTraceWriter, open_probe_runtime

    if approve and reject:
        raise typer.BadParameter("Cannot specify both --approve and --reject.")

    from minionprobe.runtime import validate_outputs

    project_dir = _target(project_dir)
    validate_outputs(project_dir, trace)
    report = inspect_openminion_project(project_dir)
    if not report.suggested_patches:
        if report.findings:
            render_diagnostic_report(console, report)
            raise typer.Exit(3 if any(f.code == "CONFIG_INVALID_JSON" for f in report.findings) else 4)
        console.print("No configuration changes needed.")
        return
    if not (approve or reject or sys.stdin.isatty()):
        raise ValueError("Non-interactive input: specify --approve or --reject. Nothing written.")
    from minionprobe.agent import build_default_patch_proposal, run_guarded_patch
    from minionprobe.tools import prepare_patch

    proposal = build_default_patch_proposal(report)
    if proposal is None:
        raise typer.Exit(4)
    if any(
        f.severity == "error" and f.code not in {"ACTION_POLICY_INVALID_MODE", "CONFIG_SCHEMA_ERROR"}
        for f in report.findings
    ):
        render_diagnostic_report(console, report)
        raise typer.Exit(4)
    try:
        prepare_patch(proposal)
    except ValueError as exc:
        console.print(Text(str(exc), style="red"))
        raise typer.Exit(4) from None
    console.print(
        Text(
            f"Target: {proposal.target_path}\nMerge: {json.dumps(proposal.patch_updates, sort_keys=True)}"
        )
    )
    for recommendation in proposal.key_envs:
        console.print(Text(recommendation + " The private backup retains the old key.", style="yellow"))

    def handler(name, args, approval_id):
        if approve or reject:
            return approve
        return _interactive_approval(name, args, approval_id)

    settings = _resolve_settings(
        env_file=env_file,
        provider=provider,
        model=model,
        base_url=base_url,
        mock=mock,
    )
    trace_writer = JsonlTraceWriter(trace) if trace is not None else None

    with open_probe_runtime(settings=settings, use_mock=mock, action_policy_mode="ask") as managed:
        result = run_guarded_patch(
            managed=managed,
            proposal=proposal,
            approval_handler=handler,
            trace=trace_writer,
        )

    render_patch_result(console, result)
    if not result.verified:
        raise typer.Exit(6)
    if not result.approved:
        raise typer.Exit(5)


@app.command()
@_checked
def demo(
    mock: bool = typer.Option(
        True,
        "--mock/--live",
        help="Run with the deterministic local mock server (--mock, default) or live .env model (--live).",
    ),
    suite_path: Optional[Path] = typer.Option(
        None,
        "--suite",
        help="Regression suite YAML to execute during the demo.",
    ),
    source_fixture: Optional[Path] = typer.Option(
        None,
        "--fixture",
        help="Sample broken OpenMinion project copied into a temp sandbox for the demo.",
    ),
    env_file: Optional[Path] = typer.Option(
        None, "--env-file", help="Path to .env file for --live mode."
    ),
) -> None:
    """Run an end-to-end MinionProbe showcase: diagnose -> reject write -> approve write -> regress."""
    from minionprobe.agent import (
        build_default_patch_proposal,
        run_agent_diagnosis,
        run_guarded_patch,
    )
    from minionprobe.runner import run_regression_suite
    from minionprobe.runtime import (
        JsonlTraceWriter,
        open_probe_runtime,
        validate_outputs,
    )

    suite_path, suite = _suite(suite_path, mock)
    source_fixture = _target(source_fixture or _resource("examples/broken_agent_project"))
    settings = _resolve_settings(env_file=env_file, provider=None, model=None, base_url=None, mock=mock)
    trace_path = Path("reports/demo_trace.jsonl")
    reg_trace = Path("reports/demo_regression_trace.jsonl")
    reg_md = Path("reports/demo_regression_report.md")
    validate_outputs(source_fixture, trace_path, reg_trace, reg_md, sources=(suite_path,))
    with tempfile.TemporaryDirectory(prefix="minionprobe-demo-") as tmp_dir:
        project = Path(tmp_dir) / "target_project"
        shutil.copytree(source_fixture, project, symlinks=True)
        trace = JsonlTraceWriter(trace_path)
        with open_probe_runtime(settings=settings, use_mock=mock) as managed:
            env_info = inspect_environment()
            render_demo_header(
                console,
                model=managed.settings.model,
                openminion_version=env_info.openminion_version,
                python_version=env_info.python_version,
            )
            render_step_header(console, 1, "Read-Only Diagnosis", "READ_ONLY", style="cyan")
            report, output, meta = run_agent_diagnosis(
                managed=managed, target_project=project, trace=trace
            )
            render_diagnostic_report(console, report, output, meta)
            if meta["validation_fallback"]:
                raise typer.Exit(1)
            approve_result = None
            for allow, step_num, title, tag, style in [
                (False, 2, "ActionPolicy Rejection", "WRITE_SAFE · Safe No-Op", "yellow"),
                (True, 3, "ActionPolicy Approval", "WRITE_SAFE · Backup + Atomic", "green"),
            ]:
                proposal = build_default_patch_proposal(report)
                if not proposal:
                    raise ValueError("Demo requires a repairable fixture.")
                render_step_header(console, step_num, title, tag, style=style)
                result = run_guarded_patch(
                    managed=managed,
                    proposal=proposal,
                    approval_handler=lambda *_, allow=allow: allow,
                    trace=trace,
                )
                render_patch_result(console, result)
                if not result.verified or result.approved != allow or result.applied != allow:
                    raise typer.Exit(6)
                if allow:
                    approve_result = result
            render_step_header(console, 4, "Regression Suite", "Durable Sessions", style="blue")
            regression = run_regression_suite(
                managed=managed, suite=suite, target_project=project, trace_path=reg_trace
            )
            render_regression_report(console, regression)
            write_report_file(reg_md, regression_report_to_markdown(regression))
            render_demo_summary(
                console,
                before_status=report.overall_status,
                before_findings=len(report.findings),
                after_status=(approve_result.recheck if approve_result and approve_result.recheck else "healthy"),
                after_findings=(
                    approve_result.after_findings
                    if approve_result and approve_result.after_findings is not None
                    else 0
                ),
                regression=regression,
                trace_path=trace_path,
                reg_trace_path=reg_trace,
            )
            if regression.failed_cases:
                raise typer.Exit(1)


if __name__ == "__main__":
    app()
