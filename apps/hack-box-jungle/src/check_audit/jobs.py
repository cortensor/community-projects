"""The waiting line: one project at a time, so a small server never fills up."""

from __future__ import annotations

import logging
import queue
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel

from .intake import IntakeError
from .engine import Report
from .models import CheckResult

log = logging.getLogger(__name__)
MAX_WAITING = 20
AGENT = "agent:"  # owner of the projects that arrive by /check, not by the page
MAX_EACH = 2  # projects of one visitor in the line at the same time
KEEP = 200
Later = Callable[[list[CheckResult]], tuple[list[CheckResult], bool]]
MAX_TRIES = 8
REST_SECONDS = 120  # after the AI did not finish a report, before it goes on with it
BROKEN_SECONDS = 600  # an AI agent that asks again about a project that broke gets the same answer for this long
Work = Callable[["Job", str, Callable[[str | CheckResult], None]], Report]


class LineFull(RuntimeError):
    pass


class TooMany(LineFull):
    """This visitor already has projects waiting."""


class Job(BaseModel):
    id: str
    owner: str = ""
    place: str = ""  # a mark of the address it came from, to be fair with the line
    name: str
    goals: list[str]
    state: str = "waiting"  # waiting, running, done, refused, broken
    step: str = ""
    message: str = ""
    created: float
    finished: float | None = None
    results: list[CheckResult] = []
    unread: dict[str, int] = {}
    joined: bool = True  # False while the AI still has to join the repeated lines
    tries: int = 0
    tired: bool = False  # the AI never finished, and it does not try any more
    raw: list[CheckResult] = []  # what the tools said, before the AI: each try starts from here


class Line:
    def __init__(self, work: Work, folder: Path, later: Later | None = None) -> None:
        self._work, self._folder, self._later = work, folder, later
        folder.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._sources: dict[str, str] = {}
        self._queue: queue.Queue[str] = queue.Queue()
        self._lock = threading.Lock()
        saved = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime)
        for path in saved[:-KEEP]:
            path.unlink()
        for path in saved[-KEEP:]:
            try:
                job = Job.model_validate_json(path.read_text("utf-8"))
            except ValueError:
                continue  # written by an older version: kept on disk, not shown
            self._jobs[job.id] = job
        threading.Thread(target=self._run, name="check-line", daemon=True).start()
        if later:
            threading.Thread(target=self._keep_joining, name="check-join", daemon=True).start()

    def add(self, source: str, name: str, goals: list[str], owner: str, place: str = "", job_id: str = "") -> Job:
        with self._lock:
            mine = [
                job for job in self._jobs.values()
                if job.state in {"waiting", "running"} and (job.owner == owner or (place and job.place == place))
            ]
            if len(mine) >= MAX_EACH:
                raise TooMany
            if self._queue.qsize() >= MAX_WAITING:
                raise LineFull
            job = Job(
                id=job_id or secrets.token_urlsafe(12), owner=owner, place=place, name=name, goals=goals,
                created=time.time()
            )
            self._jobs[job.id] = job
            self._sources[job.id] = source
            self._queue.put(job.id)
            return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def recent(self, name: str, goals: list[str], seconds: float) -> Job | None:
        """The last report that an AI agent asked for about this project."""

        # A project that waits (hours, if this computer was off) is still the same request, and the hour
        # of a report starts when it is ready. A broken one counts for a while, so nobody runs it in a loop.
        now = time.time()
        same = [
            job for job in list(self._jobs.values())
            if job.owner.startswith(AGENT) and job.name.lower() == name.lower() and job.goals == goals
            and (job.state in {"waiting", "running"} or now - (job.finished or job.created) < (BROKEN_SECONDS if job.state == "broken" else seconds))
        ]
        return max(same, key=lambda job: job.created, default=None)

    def of(self, owner: str) -> list[Job]:
        """Newest first. Nobody sees projects of someone else."""

        mine = [job for job in list(self._jobs.values()) if owner and job.owner == owner]
        return sorted(mine, key=lambda job: job.created, reverse=True)

    def waiting(self) -> int:
        return sum(job.state in {"waiting", "running"} for job in list(self._jobs.values()))

    def ahead(self, job: Job) -> int:
        """How many projects go before this one."""

        if job.state != "waiting":
            return 0
        return sum(
            other.state in {"waiting", "running"} and other.created < job.created
            for other in list(self._jobs.values())
        )

    def _run(self) -> None:
        while True:
            job = self._jobs[self._queue.get()]
            source = self._sources.pop(job.id)
            job.state = "running"

            def step(news: str | CheckResult, job: Job = job) -> None:
                if isinstance(news, CheckResult):
                    job.results = [*job.results, news]
                else:
                    job.step = news

            try:
                report = self._work(job, source, step)
                job.results, job.unread, job.joined = report.results, report.unread, report.joined
                job.raw = [] if report.joined else report.results
                job.state = "done"
            except IntakeError as exc:
                job.state, job.message = "refused", str(exc)
            except Exception:
                log.exception("Audit %s stopped", job.id)
                job.state = "broken"
                job.message = "Something failed on our side. Nothing was decided about your project."
            finally:
                job.step, job.finished = "", time.time()
                try:
                    self._save(job)
                except Exception:  # whatever happens to one report, the line goes on
                    log.exception("Audit %s could not be saved", job.id)

    def _save(self, job: Job) -> None:
        try:
            (self._folder / f"{job.id}.json").write_text(job.model_dump_json(), "utf-8")
        except (OSError, ValueError):
            log.exception("Audit %s could not be saved", job.id)  # the line must go on

    def _keep_joining(self) -> None:
        """The AI goes through the finished reports, one at a time, and never holds the line."""

        rest: dict[str, float] = {}
        while True:
            time.sleep(1)
            try:
                now = time.monotonic()
                late = [
                    j for j in list(self._jobs.values())
                    if j.state == "done" and not j.joined and j.tries < MAX_TRIES and rest.get(j.id, 0) <= now
                ]
                if not late:
                    continue
                job = min(late, key=lambda j: (j.tries, j.created))
                job.tries += 1
                job.results, job.joined = self._later(job.raw or job.results)
                if job.joined:
                    job.raw = []
                else:
                    job.tired = job.tries >= MAX_TRIES
                    rest[job.id] = time.monotonic() + REST_SECONDS
                self._save(job)
            except Exception:
                log.exception("The AI could not work on a report")
                time.sleep(30)
