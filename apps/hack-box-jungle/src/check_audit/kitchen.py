"""The kitchen: this computer asks the public door for work, does it, and brings the report back.

Nobody can knock here: every connection starts from this side. If it is off, the projects wait in the
line of the door (see cloud/), and it goes on with them when it starts again.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .engine import Minds, audit, join_later, minds_for
from .jobs import Job, Line
from .models import CheckResult
from .report import to_markdown
from .scanners import clean_leftovers, run_docker
from .shell import run_capped

log = logging.getLogger(__name__)
ASK_SECONDS = 4
NEWS_SECONDS = 3
# Everything that a bad connection can do: no answer, half an answer, or one that is not JSON.
BAD_LINE = (OSError, ValueError, http.client.HTTPException)


class Door:
    def __init__(self, address: str, key: str) -> None:
        self._address, self._key = address.rstrip("/"), key

    def say(self, what: str, **fields: object) -> dict:
        request = urllib.request.Request(
            f"{self._address}/api/kitchen/{what}", json.dumps(fields).encode(), method="POST",
            headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "User-Agent": "check-kitchen"},
        )
        with urllib.request.urlopen(request, timeout=30) as reply:
            return json.load(reply)

    def insist(self, what: str, **fields: object) -> dict:
        """For a finished report: the internet may come back in a minute."""

        wait, refused = 2, 0
        while True:
            try:
                return self.say(what, **fields)
            except urllib.error.HTTPError as exc:
                if exc.code < 500 and exc.code != 429:
                    log.error("The door refused %s: %s", what, exc.code)
                    return {}
                refused += 1
                if refused > 10:
                    log.error("The door cannot take %s", what)
                    return {}
            except BAD_LINE:
                pass
            time.sleep(wait)
            wait = min(wait * 2, 60)


def _fitting(results: list[CheckResult]) -> list[CheckResult]:
    """A project made to give thousands of warnings must not be too big for the door: the worst stay."""

    most = 200
    while True:
        kept = [r.model_copy(update={"items": r.items[:most]}) for r in results]
        if sum(len(r.model_dump_json()) for r in kept) < 700_000 or most < 2:
            return kept
        most //= 2


def _shown(results: list[CheckResult]) -> list[dict]:
    """What the page needs. Logs and pages of a project stay here."""

    rows = [result.model_dump() for result in results]
    for row in rows:
        for item in row["items"]:
            for finding in (item["finding"], *item["also"]):
                finding.pop("evidence")
    return rows


class Remote(Line):
    """The same line, but each finished report also goes to the door."""

    def __init__(self, door: Door, work, folder: Path, later) -> None:
        self._door, self.sent = door, set()
        super().__init__(work, folder, later)

    def _save(self, job: Job) -> None:
        super()._save(job)
        results = _fitting(job.results)
        report = to_markdown(job.name, results, job.unread)
        left = sum(len(r.items) for r in job.results) - sum(len(r.items) for r in results)
        if left:
            report += f"\n{left} more warnings did not fit. The most serious ones are above.\n"
        sent = self._door.insist(
            "done", id=job.id, state=job.state, message=job.message, results=_shown(results), unread=job.unread,
            joined=job.joined, tired=job.tired, report=report[:700_000],
        )
        if not sent:  # the door answered, but it could not take it: the line must go on
            self._door.insist(
                "done", id=job.id, state="broken", results=[], unread={}, joined=True, tired=False, report="",
                message="Something failed on our side. Nothing was decided about your project.",
            )
        self.sent.add(job.id)
        if job.joined or job.tired or not sent.get("kept"):
            # Nothing more to do with it, or its owner deleted it: no copy stays on this computer.
            (self._folder / f"{job.id}.json").unlink(missing_ok=True)
            self._jobs.pop(job.id, None)


def serve(door: Door, line: Remote, tokens: dict[str, str], stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            told = door.say("next")
        except BAD_LINE:
            stop.wait(15)
            continue
        if not told.get("id"):
            stop.wait(ASK_SECONDS)
            continue
        tokens[told["id"]] = told["token"]
        job = line.add(f"https://github.com/{told['name']}", told["name"], told["goals"], told["id"], job_id=told["id"])
        news = ""
        while job.state in {"waiting", "running"}:
            stop.wait(NEWS_SECONDS)
            latest = json.dumps([job.step, len(job.results)])
            try:
                # Saying the same again is how the door knows that we are awake.
                door.say("alive") if latest == news else door.say("step", id=job.id, step=job.step, results=_shown(_fitting(job.results)))
                news = latest
            except BAD_LINE:
                pass
        tokens.pop(job.id, None)
        while job.id not in line.sent and not stop.is_set():
            stop.wait(0.2)  # asking before the report is there would put it in line again
        line.sent.discard(job.id)


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    address, key = os.environ.get("DOOR_URL", ""), os.environ.get("KITCHEN_KEY", "")
    config = os.environ.get("CHECK_CONFIG", ".openminion/agents.json")
    if not address.startswith(("https://", "http://127.0.0.1:")) or len(key) < 32:
        raise SystemExit("Set DOOR_URL (https) and KITCHEN_KEY.")
    if not Path(config).is_file():
        raise SystemExit(f"No model configured. Run check-configure first ({config} is missing).")
    while True:  # at startup Docker may need some seconds more than we do
        if run_capped(["docker", "info"], timeout=30).returncode == 0:
            break
        log.warning("Docker is not ready yet.")
        time.sleep(10)
    clean_leftovers()
    minds = minds_for(config, os.environ.get("CHECK_MODEL_NAME", "the configured model"))
    tokens: dict[str, str] = {}

    def work(job, source, progress):
        return audit(source, job.goals, Minds(), run=run_docker, token=tokens.get(job.id, ""), progress=progress)

    door = Door(address, key)
    line = Remote(door, work, Path(os.environ.get("CHECK_DATA", "data")) / "kitchen", lambda results: join_later(results, minds))
    print(f"The kitchen is open for {address}", flush=True)
    serve(door, line, tokens, threading.Event())


if __name__ == "__main__":
    main()
