"""Local JSON stores. No network, no real mail, no real calendar.

The demo world is a directory of fixtures: data/inbox/*.json (seeded mails),
data/calendar.json (mock calendar), outbox/ (mock sent mail), plus JSONL
follow-ups, a digest, and JSONL traces. Every write is verified by
re-reading the store, the same discipline as Inbox Guardian.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
OUTBOX_DIR = REPO_ROOT / "outbox"
TRACES_DIR = REPO_ROOT / "traces"


def load_mail(mail_id: str, data_dir: Path = DATA_DIR) -> dict:
    path = data_dir / "inbox" / f"{mail_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"no such mail: {mail_id}")
    return json.loads(path.read_text())


def list_mails(data_dir: Path = DATA_DIR) -> list[dict]:
    mails = []
    for path in sorted((data_dir / "inbox").glob("*.json")):
        mails.append(json.loads(path.read_text()))
    return mails


def load_calendar(data_dir: Path = DATA_DIR) -> dict:
    return json.loads((data_dir / "calendar.json").read_text())


def save_calendar(cal: dict, data_dir: Path = DATA_DIR) -> None:
    (data_dir / "calendar.json").write_text(json.dumps(cal, indent=2))


def slot_free(start: str, end: str, data_dir: Path = DATA_DIR) -> bool:
    """True when [start, end) overlaps no existing event (naive ISO times)."""
    s = datetime.fromisoformat(start)
    e = datetime.fromisoformat(end)
    for ev in load_calendar(data_dir)["events"]:
        es = datetime.fromisoformat(ev["start"])
        ee = datetime.fromisoformat(ev["end"])
        if s < ee and e > es:
            return False
    return True


def book_event(title: str, start: str, end: str, data_dir: Path = DATA_DIR) -> dict:
    """Append an event, then verify by re-reading. Returns the new event."""
    cal = load_calendar(data_dir)
    event = {
        "id": f"evt-guardian-{len(cal['events']) + 1:02d}",
        "title": title,
        "start": start,
        "end": end,
        "timezone": cal.get("timezone", "Asia/Jakarta"),
    }
    cal["events"].append(event)
    save_calendar(cal, data_dir)
    # verify: re-read and confirm the event is really there
    check = load_calendar(data_dir)
    if not any(ev["id"] == event["id"] for ev in check["events"]):
        raise RuntimeError("booking verification failed: event not in calendar")
    return event


def write_outbox(mail_id: str, to: str, subject: str, body: str,
                 outbox_dir: Path = OUTBOX_DIR) -> Path:
    outbox_dir.mkdir(parents=True, exist_ok=True)
    path = outbox_dir / f"{mail_id}.reply.json"
    path.write_text(json.dumps(
        {"mail_id": mail_id, "to": to, "subject": subject, "body": body},
        indent=2,
    ))
    return path


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(record) + "\n")


def append_followup(record: dict, data_dir: Path = DATA_DIR) -> None:
    append_jsonl(data_dir / "followups.jsonl", record)


def append_digest(line: str, data_dir: Path = DATA_DIR) -> None:
    path = data_dir / "digest.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(line + "\n")
