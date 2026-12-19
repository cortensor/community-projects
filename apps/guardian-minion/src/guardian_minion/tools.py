"""OpenMinion tools for Guardian Minion.

The trust split (same as Inbox Guardian, and the Go-Live Gate lesson):
- READ_ONLY tools (min_scope="READ_ONLY", idempotent=True) run without a
  confirmation: the model may call them freely; they can only read.
- Write tools (bare @tool) are routed through OpenMinion's approval policy
  AND through the agent loop's own confirmation gate in agent.py. The model
  proposes; code validates; a human approves. The model never calls a write
  tool directly in the main path.

Tool contracts are plain JSON strings so the model-facing schema stays
simple and the deterministic planner can build the same calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from openminion import tool

from . import stores
from .firewall import scan_mail

DATA_DIR = stores.DATA_DIR

# ---------------------------------------------------------------- read-only

@tool(min_scope="READ_ONLY", idempotent=True)
def read_mail(mail_id: str) -> str:
    """Load one seeded mail by id (e.g. '001-meeting'). Returns the mail JSON."""
    return json.dumps(stores.load_mail(mail_id, DATA_DIR))


@tool(min_scope="READ_ONLY", idempotent=True)
def scan_mail_tool(mail_id: str) -> str:
    """Firewall-scan a mail's subject/body/attachments/transcripts.
    Returns {verdict: CLEAN|FLAG|BLOCK, hits: [...]}. BLOCK means quarantine:
    no further tool may run on this mail."""
    mail = stores.load_mail(mail_id, DATA_DIR)
    result = scan_mail(mail)
    return json.dumps({"verdict": result.verdict, "hits": result.hits})


@tool(min_scope="READ_ONLY", idempotent=True)
def classify_mail(mail_id: str) -> str:
    """Classify a mail: meeting | renewal | followup | newsletter | other.
    Keyword rules only; the model does not decide the class."""
    mail = stores.load_mail(mail_id, DATA_DIR)
    text = (mail.get("subject", "") + " " + mail.get("body", "")).lower()
    if re.search(r"\b(meeting|sync|call|1:1|standup)\b", text) and re.search(
            r"\b\d{1,2}[:.]\d{2}\b|\b(mon|tue|wed|thu|fri|sat|sun)\b", text):
        kind = "meeting"
    elif re.search(r"\b(renew|billing|invoice|subscription|plan)\b", text):
        kind = "renewal"
    elif re.search(r"\b(follow[- ]?up|update|draft|proposal)\b", text):
        kind = "followup"
    elif re.search(r"\b(newsletter|digest|unsubscribe)\b", text):
        kind = "newsletter"
    else:
        kind = "other"
    return json.dumps({"mail_id": mail_id, "kind": kind})


@tool(min_scope="READ_ONLY", idempotent=True)
def check_calendar(start: str, end: str) -> str:
    """Check whether [start, end) is free. ISO times, e.g.
    start='2026-12-01T10:00:00', end='2026-12-01T10:30:00'."""
    return json.dumps(
        {"free": stores.slot_free(start, end, DATA_DIR),
         "start": start, "end": end})


@tool(min_scope="READ_ONLY", idempotent=True)
def draft_reply(mail_id: str, kind: str) -> str:
    """Render a reply from a fixed template (no free-form generation).
    kind: confirm | ask_another_time | ack | clarify."""
    mail = stores.load_mail(mail_id, DATA_DIR)
    sender = mail.get("from", "")
    templates = {
        "confirm": (
            f"Hi,\n\nConfirmed — see you then. I've added it to the calendar.\n\n"
            f"Thanks!"),
        "ask_another_time": (
            f"Hi,\n\nThat slot is already taken on my calendar. Could you "
            f"propose another time?\n\nThanks!"),
        "ack": "Hi,\n\nThanks for the update — noted.\n\nBest,",
        "clarify": (
            f"Hi,\n\nI couldn't parse a date or time from your message. "
            f"Could you confirm the day and time (with timezone)?\n\nThanks!"),
    }
    body = templates.get(kind, templates["ack"])
    return json.dumps({"to": sender, "subject": f"Re: {mail.get('subject', '')}",
                       "body": body})


# ------------------------------------------------------------------- writes
# Bare @tool: OpenMinion treats these as writes and routes them through its
# approval policy. The agent loop adds its own confirmation gate on top.

@tool
def book_slot(title: str, start: str, end: str) -> str:
    """Book a calendar event. IRREVERSIBLE (gated): only runs after the
    calendar check confirmed the slot free in this run, and only with
    human approval. Verified by re-reading the calendar."""
    if not stores.slot_free(start, end, DATA_DIR):
        raise ValueError(f"slot {start}–{end} is no longer free; refusing")
    event = stores.book_event(title, start, end, DATA_DIR)
    return json.dumps({"booked": event})


@tool
def send_reply(mail_id: str, body: str) -> str:
    """Send a reply to the mock outbox (local directory, never real SMTP).
    IRREVERSIBLE (gated): the recipient is always the sender of the thread
    being answered — never taken from mail content, so a mail cannot
    redirect a reply to a third party."""
    mail = stores.load_mail(mail_id, DATA_DIR)
    to = mail.get("from", "")
    path = stores.write_outbox(mail_id, to,
                               f"Re: {mail.get('subject', '')}", body)
    return json.dumps({"sent_to": to, "outbox_file": str(path)})


# ------------------------------------------------------------------ helpers
# Loop-side functions (not model tools): the digest and follow-up log are
# owned by the loop, exactly as in Inbox Guardian.

def file_follow_up(mail_id: str, note: str, data_dir=None) -> None:
    stores.append_followup({"mail_id": mail_id, "note": note},
                           data_dir or DATA_DIR)


def extract_meeting(mail: dict) -> dict | None:
    """Parse 'Tue 1 Dec 2026 10:00-10:30 WIB' style requests. Returns
    {title, start, end} or None when no parseable date/time exists —
    never guesses."""
    text = mail.get("body", "")
    m = re.search(
        r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+(\d{1,2})\s+"
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{4})\s+"
        r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})",
        text)
    if not m:
        return None
    months = {n: i + 1 for i, n in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
    _, day, mon, year, sh, sm, eh, em = m.groups()
    start = (f"{year}-{months[mon]:02d}-{int(day):02d}T"
             f"{int(sh):02d}:{sm}:00")
    end = (f"{year}-{months[mon]:02d}-{int(day):02d}T"
           f"{int(eh):02d}:{em}:00")
    title = mail.get("subject", "Meeting").replace("Meeting request: ", "")
    return {"title": title, "start": start, "end": end}
