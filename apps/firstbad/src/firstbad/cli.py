"""Command line: firstbad check | demo | report."""

from __future__ import annotations

import argparse
import sys
from importlib import resources
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.text import Text

from . import __version__
from .bisect import Result, as_yes_no, search
from .pypi import PackageNotFound, Release, fetch_project, releases_from_json, select_range
from .report import print_answer, write_reports
from .runner import TestRunner, env_from_args
from .strip import strip_lines
from .verdict import Status, Verdict


def _console(plain: bool) -> Console:
    return Console(no_color=plain, highlight=False, emoji=False)


def _load_releases(
    console: Console, package: str, first: str | None, last: str | None, include_pre: bool
) -> list[Release]:
    try:
        data = fetch_project(package)
    except PackageNotFound as exc:
        console.print(f"[red]{exc}[/red]")
        raise SystemExit(2) from exc
    except OSError as exc:
        console.print(f"[red]Couldn't reach PyPI: {exc}[/red]")
        raise SystemExit(2) from exc
    releases = select_range(releases_from_json(data, include_pre=include_pre), first, last)
    if not releases:
        console.print("[red]No releases in that range.[/red]")
        raise SystemExit(2)
    return releases


def run_search(
    console: Console,
    package: str,
    releases: list[Release],
    runner: TestRunner,
    *,
    known_bad: str | None,
    label: str,
    yes_no: bool = False,
) -> Result:
    names = [r.version for r in releases]
    seen: dict[str, Verdict] = {}
    log: list[Text] = []

    def view():
        return Group(
            *strip_lines(names, seen, width=max(20, console.width - 2)), Text(""), *log[-8:]
        )

    with Live(view(), console=console, refresh_per_second=8, transient=True) as live:

        def on_result(_i: int, verdict: Verdict) -> None:
            seen[verdict.version] = verdict
            tag = {
                Status.BUG: "[red]bug[/red]",
                Status.OK: "[green]ok[/green]",
                Status.CANT_RUN: "[yellow]can't run[/yellow]",
            }[verdict.status]
            cached = " (cached)" if verdict.cached else f" {verdict.seconds:.0f}s"
            line = Text.from_markup(f"  {verdict.version:>12}  {tag}{cached}  ")
            line.append(verdict.reason[:90], style="dim")
            log.append(line)
            console.print(line) if not console.is_terminal else live.update(view())

        check = as_yes_no(runner.check) if yes_no else runner.check
        console.print(
            f"[bold]{label}[/bold]  {package}: {names[0]} .. {names[-1]} ({len(names)} releases)"
        )
        result = search(package, releases, check, known_bad=known_bad, on_result=on_result)
    if console.is_terminal:
        for line in log:
            console.print(line)
    console.print()
    return result


def cmd_check(args: argparse.Namespace) -> int:
    console = _console(args.plain)
    test = Path(args.test)
    if not test.is_file():
        console.print(f"[red]No test file at {test}[/red]")
        return 2
    try:
        env = env_from_args(args.env)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        return 2
    releases = _load_releases(console, args.package, args.first, args.last, args.pre)
    runner = TestRunner(
        args.package,
        test,
        symptom=args.symptom,
        extra_requirements=args.with_,
        timeout=args.timeout,
        env=env,
        use_cache=not args.no_cache,
    )
    result = run_search(
        console, args.package, releases, runner, known_bad=args.bad, label="Checking"
    )
    print_answer(console, result)
    if args.out:
        paths = write_reports(result, Path(args.out), test_name=test.name)
        console.print("Report: " + ", ".join(str(p) for p in paths))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    console = _console(args.plain)
    console.print(Text("FirstBad demo: openminion#251", style="bold"))
    console.print(
        "A provider failure was returned as a normal answer. Which releases have "
        "the bug, and does a plain yes/no bisect get it right?\n"
    )
    releases = _load_releases(console, "openminion", args.first, args.last, False)
    test_ref = resources.files("firstbad") / "demos" / "openminion_251.py"
    with resources.as_file(test_ref) as test:
        runner = TestRunner(
            "openminion",
            Path(test),
            symptom="returned as a normal answer",
            timeout=args.timeout,
            use_cache=not args.no_cache,
        )
        result = run_search(
            console, "openminion", releases, runner, known_bad=None, label="FirstBad"
        )
        print_answer(console, result, title="FirstBad")
        if not args.no_compare:
            console.print()
            naive = search("openminion", releases, as_yes_no(runner.check))
            print_answer(console, naive, title="Plain yes/no bisect, same test, same runs")
            _compare(console, result, naive)
        if args.out:
            paths = write_reports(result, Path(args.out), test_name="openminion_251.py")
            console.print("Report: " + ", ".join(str(p) for p in paths))
    return 0


def _compare(console: Console, ours: Result, naive: Result) -> None:
    diffs = []
    ours_start = ours.broke_in or ours.present_since_oldest
    naive_start = naive.broke_in or naive.present_since_oldest
    if ours_start != naive_start:
        diffs.append(
            f"the yes/no bisect says the bug starts at {naive_start}; FirstBad says {ours_start}"
        )
    if ours.fixed_in != naive.fixed_in:
        diffs.append(f"fixed in: yes/no says {naive.fixed_in}, FirstBad says {ours.fixed_in}")
    if ours.still_broken != naive.still_broken:
        diffs.append(
            f"still broken: yes/no says {naive.still_broken}, FirstBad says {ours.still_broken}"
        )
    if not diffs:
        console.print("[dim]Both agree on this case.[/dim]")
        return
    console.print(Text("Where they disagree", style="bold"))
    for d in diffs:
        console.print(f"  - {d}")
    cant = [v for v in ours.verdicts.values() if v.status is Status.CANT_RUN]
    if cant:
        console.print(
            "  The yes/no bisect counted these as the bug, though the test never "
            "reached the bug there:"
        )
        for v in cant:
            console.print(f"    {v.version}: {v.reason}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="firstbad",
        description="Find which release of a Python package broke something, which release "
        "fixed it, and whether the latest is still broken.",
    )
    p.add_argument("--version", action="version", version=f"firstbad {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--from", dest="first", help="oldest release to test")
        sp.add_argument("--to", dest="last", help="newest release to test")
        sp.add_argument("--timeout", type=float, default=180, help="seconds per test run")
        sp.add_argument("--no-cache", action="store_true", help="ignore cached verdicts")
        sp.add_argument("--out", help="write firstbad-report.md and .json to this folder")
        sp.add_argument("--plain", action="store_true", help="no colours")

    c = sub.add_parser("check", help="bisect a package's releases with your own test file")
    c.add_argument("package")
    c.add_argument(
        "--test",
        required=True,
        help="a Python file: exits 0 when correct, AssertionError when the bug shows",
    )
    c.add_argument("--symptom", help="text that must appear in the failure to count as the bug")
    c.add_argument("--bad", help="a release where you know the bug happens")
    c.add_argument(
        "--with",
        dest="with_",
        action="append",
        default=[],
        help="extra requirement to install next to the package (repeatable)",
    )
    c.add_argument(
        "--env",
        action="append",
        default=[],
        metavar="NAME[=VALUE]",
        help="pass a variable to your test: NAME from your shell, or NAME=VALUE (repeatable). "
        "Tests get no other variables from your shell.",
    )
    c.add_argument("--pre", action="store_true", help="include pre-releases")
    common(c)
    c.set_defaults(func=cmd_check)

    d = sub.add_parser("demo", help="run the bundled openminion#251 example (no key needed)")
    d.add_argument(
        "--no-compare", action="store_true", help="skip the plain yes/no bisect comparison"
    )
    common(d)
    d.set_defaults(func=cmd_demo, first="0.1.0")

    from .report_cmd import add_parser as add_report

    add_report(sub, common)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nStopped. Verdicts so far are cached; run again to continue.", file=sys.stderr)
        return 130
