"""The release strip: one cell per release, with the boundaries marked."""

from __future__ import annotations

from rich.text import Text

from .verdict import Status, Verdict

SYMBOL = {Status.BUG: "x", Status.OK: ".", Status.CANT_RUN: "?"}
STYLE = {Status.BUG: "bold red", Status.OK: "green", Status.CANT_RUN: "yellow"}
LEGEND = "x bug   . ok   ? couldn't run   (blank) not tested"


def strip_lines(
    releases: list[str],
    verdicts: dict[str, Verdict],
    marks: dict[str, str] | None = None,
    *,
    width: int = 100,
) -> list[Text]:
    """Return the strip as rich Text lines.

    marks maps a version to a short label ("broke in", "fixed in"); a caret is
    drawn under that release with its label on the next line.
    """
    marks = marks or {}
    n = len(releases)
    if n == 0:
        return [Text("(no releases)")]
    gap = 3 if n * 3 <= width else (2 if n * 2 <= width else 1)
    first, last = releases[0], releases[-1]
    total = (n - 1) * gap + 1
    header = Text(first)
    pad = max(1, total - len(first) - len(last))
    header.append(" " * pad + last)

    cells = Text()
    carets = [" "] * total
    for i, version in enumerate(releases):
        verdict = verdicts.get(version)
        ch = SYMBOL[verdict.status] if verdict else " "
        style = STYLE[verdict.status] if verdict else ""
        cells.append(ch, style=style)
        if i < n - 1:
            cells.append(" " * (gap - 1))
        if version in marks:
            carets[i * gap] = "^"
    lines = [header, cells]
    if marks:
        lines.append(Text("".join(carets).rstrip(), style="bold"))
        label = [" "] * (total + 40)
        for i, version in enumerate(releases):
            if version in marks:
                text = f"{marks[version]} {version}"
                start = i * gap
                if any(c != " " for c in label[start : start + len(text) + 1]):
                    continue
                label[start : start + len(text)] = list(text)
        lines.append(Text("".join(label).rstrip(), style="bold"))
    lines.append(Text(LEGEND, style="dim"))
    return lines


def plain_strip(
    releases: list[str], verdicts: dict[str, Verdict], marks: dict[str, str] | None = None
) -> str:
    return "\n".join(line.plain for line in strip_lines(releases, verdicts, marks))
