"""The answer, in the terminal and as report files."""

from __future__ import annotations

import json
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.text import Text

from .bisect import Boundary, Result
from .strip import plain_strip, strip_lines
from .verdict import Status


def marks(result: Result) -> dict[str, str]:
    out = {}
    if result.unconfirmed:
        return out
    if result.broke:
        out[result.broke.after] = "broke in"
    elif result.present_since_oldest:
        out[result.present_since_oldest] = "since"
    if result.fixed:
        out[result.fixed.after] = "fixed in"
    return out


def _boundary_text(boundary: Boundary | None) -> str:
    if boundary is None:
        return "-"
    if boundary.exact:
        return boundary.after
    return (
        f"{boundary.after} (somewhere after {boundary.before}; "
        f"{len(boundary.untestable_between)} release(s) between couldn't run)"
    )


def answer_rows(result: Result) -> list[tuple[str, str]]:
    if result.latest is None:
        return [("Answer", "The test couldn't run on any release.")]
    if not result.bug_found:
        latest = result.releases[-1]
        return [("Answer", f"No tested release showed the bug (latest tested: {latest}).")]
    if result.unconfirmed:
        text = (
            "Unconfirmed. The test failed on every release it could run on, so it may "
            "always fail. No release is shown to be good or fixed."
        )
        return [("Answer", text)]
    still = {True: "yes", False: "no", None: "unknown"}[result.still_broken]
    where = result.latest.version
    if result.still_broken is None:
        where = f"newer releases couldn't run the test; last one that could: {where}"
    rows = [("Still broken on latest", f"{still} ({where})")]
    if result.broke:
        rows.append(("Broke in", _boundary_text(result.broke)))
    elif result.present_since_oldest:
        rows.append(
            (
                "Broke in",
                f"{result.present_since_oldest} or earlier (no older release showed a result)",
            )
        )
    else:
        shown = [v.version for v in result.verdicts.values() if v.status is Status.BUG]
        rows.append(("Broke in", f"not found (the bug shows on {', '.join(shown)})"))
    if result.fixed:
        rows.append(("Fixed in", _boundary_text(result.fixed)))
    elif not result.still_broken:
        rows.append(("Fixed in", "not found"))
    spec = result.affected_specifier()
    if spec:
        rows.append(("Affected", spec))
    rows.append(("Advice", result.pin_advice()))
    return rows


def print_answer(console: Console, result: Result, *, title: str = "Answer") -> None:
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    for key, value in answer_rows(result):
        table.add_row(key, value)
    console.print(Text(title, style="bold underline"))
    console.print(table)
    console.print()
    for line in strip_lines(
        result.releases, result.verdicts, marks(result), width=max(20, console.width - 2)
    ):
        console.print(line)
    console.print()
    cant = [v for v in result.verdicts.values() if v.status is Status.CANT_RUN]
    if cant:
        console.print(Text("Couldn't run (not counted either way):", style="yellow"))
        for v in cant:
            console.print(f"  {v.version}: {v.reason}")
    for note in result.notes:
        console.print(Text(f"Note: {note}", style="dim"))
    console.print(f"[dim]{result.tested} of {len(result.releases)} releases tested.[/dim]")


def to_json(result: Result, extra: dict | None = None) -> dict:
    def boundary(b: Boundary | None):
        return (
            None
            if b is None
            else {"before": b.before, "after": b.after, "untestable_between": b.untestable_between}
        )

    return {
        "package": result.package,
        "still_broken": result.still_broken,
        "latest": result.latest.version if result.latest else None,
        "bug_found": result.bug_found,
        "unconfirmed": result.unconfirmed,
        "broke": boundary(result.broke),
        "fixed": boundary(result.fixed),
        "present_since_oldest": result.present_since_oldest,
        "affected": result.affected_specifier(),
        "advice": result.pin_advice(),
        "releases": result.releases,
        "verdicts": {k: v.to_dict() for k, v in result.verdicts.items()},
        "notes": result.notes,
        **(extra or {}),
    }


def to_markdown(result: Result, *, test_name: str = "", extra_sections: str = "") -> str:
    lines = [f"# FirstBad report: {result.package}", ""]
    if test_name:
        lines += [f"Test: `{test_name}`", ""]
    lines += ["| | |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in answer_rows(result)]
    lines += ["", "```", plain_strip(result.releases, result.verdicts, marks(result)), "```", ""]
    lines += [
        "## Every release tested",
        "",
        "| Release | Verdict | Reason | Seconds |",
        "| --- | --- | --- | --- |",
    ]
    for v in result.verdicts.values():
        reason = v.reason.replace("|", "\\|")
        lines.append(f"| {v.version} | {v.status} | {reason} | {v.seconds:.1f} |")
    if result.notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in result.notes]
    if extra_sections:
        lines += ["", extra_sections]
    return "\n".join(lines) + "\n"


def write_reports(
    result: Result,
    out_dir: Path,
    *,
    test_name: str = "",
    extra: dict | None = None,
    extra_sections: str = "",
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "firstbad-report.md"
    js = out_dir / "firstbad-report.json"
    md.write_text(
        to_markdown(result, test_name=test_name, extra_sections=extra_sections), encoding="utf-8"
    )
    js.write_text(json.dumps(to_json(result, extra), indent=2), encoding="utf-8")
    return [md, js]
