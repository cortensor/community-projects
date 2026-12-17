"""The report as Markdown: for the terminal, for a download, and for the AI agent of a person."""

from __future__ import annotations

import html
import re

from .models import CheckResult

PACK_NAMES = {
    "secrets": "Are my keys in plain sight?", "code": "Can my code be abused?",
    "deps": "Am I using broken parts?", "devops": "Is my server built well?",
    "runs": "Does it start?", "outside": "What does a stranger see?",
}
_LABEL = {
    "pass": "CLEAR", "fail": "DANGER", "review": "TAKE A LOOK", "not_checked": "COULD NOT CHECK",
    "not_needed": "DOES NOT APPLY",
}
_VERDICT = {
    "real": "It matters here", "false_alarm": "It cannot hurt here",
    "needs_human": "The AI could not tell", "unreviewed": "Only the tool's word",
}
_STATE = {"ran": "ran", "not_needed": "does not apply", "failed": "could not check"}


def _plain(text: str) -> str:
    """Model and repo text must not become links, images or HTML."""

    return re.sub(r"([\\`*_\[\]()!|#])", r"\\\1", html.escape(" ".join(text.split()), quote=False))


def to_markdown(
    source: str, results: list[CheckResult], unread: dict[str, int] | None = None
) -> str:
    out = ["# Hack Box Jungle report", "", f"Project: {_plain(source)}", ""]
    out += ["| Question | Result | Tools |", "|---|---|---|"]
    for r in results:
        tools = ", ".join(dict.fromkeys(f"{g.tool} {_STATE[g.state]}" for g in r.goals))  # one tool can have several jobs
        out.append(f"| {PACK_NAMES[r.check]} | **{_LABEL[r.outcome]}** | {_plain(tools)} |")
    for result in results:
        if not result.items:
            continue
        out += ["", f"## {PACK_NAMES[result.check]}"]
        for item in result.items:
            finding, review = item.finding, item.review
            lines = ", ".join(map(str, item.lines or [finding.line]))
            where = _plain(finding.file) + ("" if result.check == "outside" else f", line {lines}")
            judged = "" if review.reviewed_by in {finding.tool, "nobody"} else f"{_VERDICT[review.verdict]}, "
            out += ["", f"### {(judged + review.severity).capitalize()}: {_plain(item.joined or finding.title)}", "", f"- Where: {where}"]
            if review.reason:
                out.append(f"- Why: {_plain(review.reason)}")
            if review.fix:
                out.append(f"- Fix: {_plain(review.fix)}")
            own = f": {_plain(finding.title)}" if item.joined else ""
            out.append(f"- Found by {finding.tool} ({_plain(finding.rule)}){own}")
            for other in item.also:
                line = f"- {other.tool} says the same ({_plain(other.rule)}, {_plain(other.file)}, line {other.line}): {_plain(other.title)}"
                out.append(line + (f" Fix: {_plain(other.fix)}" if other.fix and other.fix != review.fix else ""))
            if review.reviewed_by != finding.tool:
                out.append(f"- Judged by {_plain(review.reviewed_by)}")
    out += ["", "## What this does not cover", ""]
    out += [f"- {n} {language} {'file' if n == 1 else 'files'}: we have no tool for this language yet." for language, n in (unread or {}).items()]
    out += [f"- {PACK_NAMES[r.check]} {_plain(r.summary)}" for r in results if r.summary]
    out.append("- A clear result means these tools found nothing. It does not mean the project is safe.")
    return "\n".join(out) + "\n"
