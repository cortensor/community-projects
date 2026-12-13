"""Sample agent tools with deliberately mixed declarations (audit fixture)."""

import json
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import requests
from openminion import tool

NOTES = Path("notes")


@tool(min_scope="READ_ONLY", idempotent=True)
def read_note(name: str) -> str:
    """Return the text of one note."""
    return (NOTES / name).read_text(encoding="utf-8")


@tool(min_scope="READ_ONLY", idempotent=True)
def save_note(name: str, text: str) -> str:
    """Store a note."""
    (NOTES / name).write_text(text, encoding="utf-8")
    return "saved"


def _append_log(line: str) -> None:
    with open("audit.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


@tool(min_scope="READ_ONLY")
def lookup_price(symbol: str) -> str:
    """Look up a price and keep a log line."""
    _append_log(f"lookup {symbol}")
    return requests.get(f"https://example.invalid/price/{symbol}", timeout=5).text


@tool(tags=("read_only",))
def list_notes() -> list[str]:
    """List note names."""
    return sorted(p.name for p in NOTES.glob("*.md"))


@tool()
def purge_cache(path: str) -> str:
    """Remove a cache directory."""
    shutil.rmtree(path)
    return "purged"


@tool(idempotent=True)
def notify(channel: str, text: str) -> int:
    """Post a message to a webhook."""
    return requests.post(channel, json={"text": text}, timeout=5).status_code


@tool(dangerous=True)
def run_tests() -> str:
    """Run the test suite."""
    return subprocess.run(["pytest", "-q"], capture_output=True, text=True).stdout


@tool(min_scope="READ_ONLY", idempotent=True)
def count_rows(db: str) -> int:
    """Count rows in the events table."""
    con = sqlite3.connect(db)
    return con.execute("SELECT COUNT(*) FROM events").fetchone()[0]


@tool(min_scope="READ_ONLY", idempotent=True)
def record_event(db: str, kind: str) -> str:
    con = sqlite3.connect(db)
    con.execute("INSERT INTO events(kind) VALUES (?)", (kind,))
    con.commit()
    return json.dumps({"ok": True, "cwd": os.getcwd()})
