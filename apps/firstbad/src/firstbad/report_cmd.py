"""firstbad report: from a bug report to an answer, with the OpenMinion agent."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import urllib.error
from pathlib import Path

from rich.console import Console
from rich.syntax import Syntax
from rich.text import Text

from .bisect import Result
from .pypi import Release, fetch_project, project_urls
from .report import answer_rows, print_answer, write_reports
from .runner import TestRunner
from .sources import ISSUE_URL, changes_between, fetch_changelog, fetch_issue, versions_mentioned


class Approver:
    """Decides OpenMinion approval requests for FirstBad's tools.

    Saving the test is allowed, and so is looking inside a release, which runs no
    model-written code. Running it executes code the model wrote, so
    the user sees the code and agrees first (once per version of the code, or
    for the whole run with 'a'). --yes approves everything, for CI.
    """

    def __init__(
        self, console: Console, get_code, *, yes: bool = False, interactive: bool | None = None
    ) -> None:
        self.console = console
        self.get_code = get_code
        self.all = yes
        self.interactive = sys.stdin.isatty() if interactive is None else interactive
        self.approved_code: set[str] = set()
        self.denied = 0

    def __call__(self, tool_name: str, args: dict, approval_id: str) -> bool:
        if tool_name in ("write_test", "list_releases", "inspect_package"):
            return True
        if tool_name != "run_test":
            self.denied += 1
            return False
        if self.all:
            return True
        code = self.get_code()
        if code in self.approved_code:
            return True
        if not self.interactive:
            self.console.print(
                "[yellow]Running a model-written test needs approval; "
                "rerun with --yes to allow it.[/yellow]"
            )
            self.denied += 1
            return False
        self.console.print(Text("The agent wants to run this test:", style="bold"))
        self.console.print(Syntax(code, "python", line_numbers=False))
        answer = (
            self.console.input(
                f"Run it on {args.get('version')} in a throwaway environment? "
                "[y]es / [n]o / [a]ll for this run: "
            )
            .strip()
            .lower()
        )
        if answer.startswith("a"):
            self.all = True
            return True
        if answer.startswith("y"):
            self.approved_code.add(code)
            return True
        self.denied += 1
        return False


def read_report(source: str) -> tuple[str, str]:
    """Return (text, where) for an issue URL, a file path or literal text."""
    if ISSUE_URL.match(source.strip()):
        issue = fetch_issue(source.strip())
        return issue.as_text(), issue.url
    path = Path(source)
    if len(source) < 400 and path.is_file():
        return path.read_text(encoding="utf-8")[:12000], str(path)
    return source[:12000], "text"


def draft_comment(
    result: Result, test_code: str, quote: str = "", why: str = "", notes_url: str = ""
) -> str:
    lines = [
        f"I checked this against {result.tested} of {len(result.releases)} releases of "
        f"`{result.package}` with [FirstBad](https://github.com/Investorquab/firstbad).",
        "",
    ]
    lines += [f"- **{k}:** {v}" for k, v in answer_rows(result)]
    if quote:
        lines += ["", "Release notes for the change:", "", f"> {quote}", ""]
        if why:
            lines.append(why)
        if notes_url:
            lines.append(f"(from {notes_url})")
    cant = [v for v in result.verdicts.values() if str(v.status) == "cant_run"]
    if cant:
        lines += [
            "",
            "Releases where the test couldn't run (not counted): "
            + ", ".join(f"{v.version}" for v in cant),
        ]
    lines += [
        "",
        "<details><summary>Test used</summary>",
        "",
        "```python",
        test_code.rstrip(),
        "```",
        "",
        "</details>",
    ]
    return "\n".join(lines) + "\n"


def explain(
    console: Console,
    result: Result,
    releases: list[Release],
    *,
    package: str,
    config_path,
    agent_id,
    model,
    bug: str = "",
) -> dict:
    """Find the release-note line behind the change FirstBad found."""
    from .agent import explain_change

    boundary, change = None, ""
    if result.fixed:
        boundary, change = result.fixed, "the bug stopped happening"
    elif result.broke:
        boundary, change = result.broke, "the bug started happening"
    if boundary is None:
        return {}
    try:
        data = fetch_project(package)
        found = fetch_changelog(project_urls(data))
    except (urllib.error.URLError, OSError):
        found = None
    if not found:
        return {"explain": "no release notes found"}
    url, text = found
    by_version = {r.version: r for r in releases}
    notes = changes_between(
        text,
        boundary.before,
        boundary.after,
        before_date=by_version[boundary.before].upload_time,
        after_date=by_version[boundary.after].upload_time,
    )
    if not notes:
        return {
            "explain": f"no release notes between {boundary.before} and {boundary.after}",
            "notes_url": url,
        }
    console.print(f"Reading the release notes between {boundary.before} and {boundary.after}...")
    try:
        reason, info = explain_change(
            package,
            boundary.before,
            boundary.after,
            change,
            notes,
            bug=bug,
            config_path=config_path,
            agent_id=agent_id,
            model=model,
        )
    except Exception as exc:  # a model problem must not lose the answer
        return {
            "explain": f"changelog reader failed: {type(exc).__name__}: {exc}"[:300],
            "notes_url": url,
        }
    out = {"notes_url": url, "explain_info": info}
    if reason and reason.quote:
        out.update(quote=reason.quote, why=reason.why)
    elif reason:
        out["explain"] = reason.why or "no matching release-note line"
    return out


def cmd_report(args: argparse.Namespace) -> int:
    from .agent import TestWriter, write_test_with_agent
    from .cli import _console, _load_releases, run_search

    console = _console(args.plain)
    try:
        text, where = read_report(args.source)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        console.print(f"[red]Couldn't read the report: {exc}[/red]")
        return 2
    releases = _load_releases(console, args.package, args.first, args.last, args.pre)
    names = [r.version for r in releases]
    reported = args.reported or (versions_mentioned(text, names) or [names[-1]])[0]
    if reported not in names:
        console.print(f"[red]{reported} is not a release of {args.package} in range.[/red]")
        return 2
    console.print(f"[bold]Report[/bold] from {where}; reproducing on {args.package} {reported}")

    work = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="firstbad-"))
    work.mkdir(parents=True, exist_ok=True)

    def on_event(tool: str, data: dict) -> None:
        res = data["result"]
        if tool == "write_test":
            ok = "saved" if res.get("ok") else f"[red]rejected: {res.get('error')}[/red]"
            console.print(f"  write_test  {ok}  symptom: {data['args'].get('symptom', '')!r}")
        elif tool == "inspect_package":
            a = data["args"]
            note = "" if res.get("ok") else f"  {res.get('error')}"
            line = f"  inspect     {a.get('version')} {a.get('what')}: {a.get('query')}{note}"
            console.print(Text(line[:160]))
        elif tool == "run_test":
            if res.get("ok"):
                console.print(
                    f"  run_test    {data['args'].get('version')}: "
                    f"{res.get('verdict')}  [dim]{res.get('reason', '')[:90]}[/dim]"
                )
            else:
                console.print(f"  run_test    [red]{res.get('error')}[/red]")

    writer = TestWriter(
        args.package, releases, work / "agent", timeout=args.timeout, on_event=on_event
    )
    approve = Approver(console, lambda: writer.code, yes=args.yes)
    try:
        draft = write_test_with_agent(
            writer,
            text,
            reported,
            approve=approve,
            config_path=args.config,
            agent_id=args.agent_id,
            model=args.model,
        )
    except Exception as exc:
        console.print(f"[red]The agent failed: {type(exc).__name__}: {exc}[/red]")
        return 1
    ledger = [{"tool": e.tool, "args": e.args, "result": e.result} for e in draft.ledger]
    (work / "ledger.json").write_text(json.dumps(ledger, indent=1), encoding="utf-8")
    if not draft.accepted:
        console.print(f"[yellow]Couldn't reproduce the report: {draft.reason}.[/yellow]")
        if draft.model_text:
            console.print(f"[dim]Agent said: {draft.model_text[:300]}[/dim]")
        console.print(f"The last test and the ledger are in {work}")
        return 1
    console.print(
        f"[green]Reproduced on {reported}[/green] after {draft.attempts} "
        f"version(s) of the test. Now checking every release.\n"
    )
    test_file = work / "firstbad_test.py"
    test_file.write_text(draft.test_code, encoding="utf-8")
    runner = TestRunner(args.package, test_file, symptom=draft.symptom, timeout=args.timeout)
    result = run_search(
        console, args.package, releases, runner, known_bad=reported, label="FirstBad"
    )
    result.needs_ok = True
    print_answer(console, result)
    extra = {}
    if not args.no_explain and not result.unconfirmed:
        extra = explain(
            console,
            result,
            releases,
            package=args.package,
            config_path=args.config,
            agent_id=args.agent_id,
            model=args.model,
            bug=f"Symptom: {draft.symptom}\n\nReport: {text[:1500]}",
        )
        if extra.get("quote"):
            console.print(Text("\nWhy it changed (release notes):", style="bold"))
            console.print(f"  > {extra['quote']}")
            console.print(f"  {extra.get('why', '')}")
        elif extra.get("explain"):
            console.print(f"[dim]Release notes: {extra['explain']}[/dim]")
    if not result.unconfirmed:
        comment = draft_comment(
            result,
            draft.test_code,
            extra.get("quote", ""),
            extra.get("why", ""),
            extra.get("notes_url", ""),
        )
        (work / "issue-comment.md").write_text(comment, encoding="utf-8")
    sections = (
        "## Test FirstBad's agent wrote\n\n"
        f"Symptom: `{draft.symptom}`. Versions of the test: {draft.attempts}.\n\n"
        f"```python\n{draft.test_code.rstrip()}\n```\n"
    )
    if extra.get("quote"):
        sections += f"\n## Why it changed\n\n> {extra['quote']}\n\n{extra.get('why', '')}\n"
    meta = {
        "source": where,
        "reported": reported,
        "symptom": draft.symptom,
        "agent_run_state": draft.run_state,
        "agent_stats": draft.stats,
        **extra,
    }
    paths = write_reports(
        result, work, test_name="firstbad_test.py", extra=meta, extra_sections=sections
    )
    console.print("\nReport: " + ", ".join(str(p) for p in paths))
    if result.unconfirmed:
        console.print("[yellow]No issue comment drafted: the result is unconfirmed.[/yellow]")
        return 1
    console.print(f"Drafted issue comment (not posted): {work / 'issue-comment.md'}")
    return 0


def add_parser(sub, common) -> None:
    r = sub.add_parser(
        "report", help="turn a bug report into a test, then check every release (needs a model)"
    )
    r.add_argument("source", help="a GitHub issue URL, a file with the report, or the text")
    r.add_argument("--package", required=True)
    r.add_argument(
        "--reported",
        help="the release the bug was reported on "
        "(default: a version the report mentions, else the latest)",
    )
    r.add_argument("--pre", action="store_true", help="include pre-releases")
    r.add_argument(
        "--yes",
        action="store_true",
        help="allow running model-written tests without asking (for CI)",
    )
    r.add_argument("--no-explain", action="store_true", help="skip the release-notes reader")
    r.add_argument("--config", help="OpenMinion config file (default: your OpenMinion setup)")
    r.add_argument("--agent-id", help="OpenMinion agent id from that config")
    r.add_argument("--model", help="model name override")
    common(r)
    r.set_defaults(func=cmd_report)
