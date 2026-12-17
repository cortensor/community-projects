"""Instructions, messages and the typed answer for the known-issue agent.

The answer is six labeled lines, not JSON, on purpose. On OpenMinion 0.1.26 every
provider except Cortensor Portal decodes JSON-looking strings inside tool arguments,
including the closure judge's final answer, and the turn then ends with "closure
judgment unavailable" (openminion#1087; repros/repro_6_json_final_answer.py).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from .issues import IssueHit

CHECK_INSTRUCTIONS = """\
You help a developer who hit an error while building with OpenMinion or Cortensor.
The message has their error and the closest issues from OpenMinion's public tracker.

You must call read_issue before you answer. An answer without reading an issue is rejected.
1. Call read_issue on the candidate most likely to be the same problem.
   If the message lists no candidates, call search_known_issues once, then read_issue.
2. Decide whether that issue is the same problem as the error. If it is not, you may read
   one more candidate.
3. Answer in the six-line format at the end of the message, and nothing else.

Rules:
- "Known: yes" only when the issue shows the same error message or clearly the same cause.
  Sharing a word such as "provider" or "session" is not enough: then answer "Known: no".
- Read at most two issues, and never repeat a tool call with the same arguments.
- Only use issue numbers that appear in the message or in your tool results.
- Copy the workaround from the issue text. Never invent one.
"""

ANSWER_FORMAT = """\
Answer with exactly these six lines, all of them, and nothing else:
Known: yes or no
Issue: #number, or none
Confidence: high, medium or low
Summary: one sentence on what is going wrong
Workaround: a command, flag or setting that the issue shows working, copied from it, or none
Next step: one sentence on what the developer should do now"""

DRAFT_INSTRUCTIONS = """\
You write bug report drafts for OpenMinion. The developer reviews each draft and files it
themselves; you never file anything.

You must call save_report_draft. A report written in your reply is not saved.
Call it once, with:
- title: one line that names the failing behavior
- body: four short sections, "Summary", "Steps to reproduce", "Expected" and "Actual"
Use only facts from the error and the conversation. Do not guess versions or settings:
the tool adds them. After the call, reply with one line: the draft's title.
"""

DRAFT_NUDGE = (
    "You did not call save_report_draft, so nothing was saved. Call save_report_draft now, "
    "with a title and the report you just wrote as the body. Do not answer in text."
)

# The turn that asks again for the six lines has its own instructions: the check turn's say
# "You must call read_issue before you answer", and with those llama3.1:8b, told only "use the
# issues you already read", called read_issue on #1, #2 and #3 (Dec 16 2026).
FORMAT_INSTRUCTIONS = """\
You help a developer who hit an error while building with OpenMinion or Cortensor.
You already read the issues listed in the message. Do not call any tool: answer from them.
Answer in the six-line format at the end of the message, and nothing else.

Rules:
- "Known: yes" only when the issue shows the same error message or clearly the same cause.
  Sharing a word such as "provider" or "session" is not enough: then answer "Known: no".
- Only use issue numbers listed in the message.
- Copy the workaround from the issue text. Never invent one.
"""

FORMAT_NUDGE_LEAD = "Your answer was not in the six-line format, so it cannot be checked."


def format_nudge(error_text: str, issue_texts: dict[int, str]) -> str:
    """Sent once, in the same session, when the agent read issues but answered in prose. It
    restates the error and names each issue already read, so nothing has to be recalled."""
    read = [f"#{number}: {text.splitlines()[0][:160]}" for number, text in sorted(issue_texts.items()) if text]
    return "\n".join(
        [
            FORMAT_NUDGE_LEAD,
            "",
            "Error:",
            error_text.strip(),
            "",
            "Issues you already read:",
            *(read or ["none"]),
            "",
            "Answer now from those issues, without calling any tool.",
            "",
            ANSWER_FORMAT,
        ]
    )


def build_check_message(
    error_text: str,
    candidates: list[IssueHit],
    source_label: str,
    retrieved_at: str,
    notes: list[dict[str, Any]],
) -> str:
    lines = ["Error:", error_text.strip(), ""]
    if candidates:
        lines.append(f"Closest issues from OpenMinion's tracker ({source_label}, retrieved {retrieved_at}):")
        for hit in candidates:
            labels = f" [{', '.join(hit.labels[:4])}]" if hit.labels else ""
            lines.append(f"- #{hit.number} ({hit.state}) {hit.title}{labels}")
    else:
        lines.append(f"No issue in OpenMinion's tracker matched the error words ({source_label}).")
    if notes:
        lines += ["", "Cortensor notes that may apply:"]
        lines += [f"- {note['title']}: {note['detail']}" for note in notes]
    # The format goes in the message, not only the instructions: OpenMinion's closure judge
    # writes the final answer and is told to keep any format the user's request asks for.
    lines += ["", ANSWER_FORMAT]
    return "\n".join(lines)


def build_draft_message(error_text: str, summary: str) -> str:
    lines = [
        "No known issue matches this error. Call the save_report_draft tool with a new bug report.",
        "",
        "Error:",
        error_text.strip(),
    ]
    if summary:
        lines += ["", f"What we know so far: {summary}"]
    return "\n".join(lines)


class Verdict(BaseModel):
    """What the agent concluded about one error."""

    known: bool
    issue: int | None = None
    confidence: Literal["high", "medium", "low"] = "low"
    summary: str = ""
    workaround: str = ""
    next_step: str = Field(default="", description="What the developer should do now")


_LABEL = re.compile(
    r"^[\s>*_\-•]*(known|issue|confidence|summary|workaround|next[ _]step)[\s*_]*:[\s*_]*(.*)$",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"#?\s*(\d{2,5})\b")
# "none", and answers that say there is none before guessing one anyway
# ("Not specified in the issue, but it may be possible to ...").
_NO_VALUE = re.compile(
    r"^(none|n/?a|null|-|no (known )?workaround|not (specified|mentioned|given|stated|provided|listed)|"
    r"the issue (does not|doesn't) (give|mention|provide|list))\b",
    re.IGNORECASE,
)


def _clean(value: str) -> str:
    value = value.strip().strip("*_").strip()
    return "" if not value or _NO_VALUE.match(value) else value


def _labeled_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    current = ""
    for line in text.splitlines():
        match = _LABEL.match(line)
        if match:
            current = match.group(1).lower().replace(" ", "_")
            fields[current] = match.group(2).strip()
        elif not line.strip():
            current = ""  # a blank line ends the field; text after it is commentary
        elif current:
            fields[current] = f"{fields[current]} {line.strip()}".strip()
    return fields


_YES_NO = re.compile(r"^(yes|no|true|false)\b(?!\s*(or|/)\s)")


def _from_fields(fields: dict[str, Any]) -> Verdict | None:
    if "known" not in fields:
        return None
    known_raw = str(fields.get("known", "")).strip().strip("*_").strip().lower()
    answer = _YES_NO.match(known_raw)
    if answer is None:  # not an answer, for example the template echoed back ("yes or no")
        return None
    known = answer.group(1) in {"yes", "true"}
    issue_raw = fields.get("issue")
    issue: int | None = None
    if isinstance(issue_raw, int):
        issue = issue_raw
    elif issue_raw is not None:
        found = _NUMBER.search(str(issue_raw))
        issue = int(found.group(1)) if found else None
    confidence = str(fields.get("confidence", "low")).strip().lower().split(" ")[0].strip(".,")
    if confidence not in {"high", "medium", "low"}:
        confidence = "low"
    return Verdict(
        known=known,
        issue=issue,
        confidence=confidence,
        summary=_clean(str(fields.get("summary", "") or "")),
        workaround=_clean(str(fields.get("workaround", "") or "")),
        next_step=_clean(str(fields.get("next_step", "") or "")),
    )


def parse_verdict(text: str) -> Verdict | None:
    """Read the six labeled lines; accept one JSON object too (some models send JSON anyway)."""
    verdict = _from_fields(_labeled_fields(text))
    if verdict is not None:
        return verdict
    decoder = json.JSONDecoder()
    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            if isinstance(value.get("known"), bool):
                value["known"] = "yes" if value["known"] else "no"
            return _from_fields({str(k).lower(): v for k, v in value.items()})
    return None
