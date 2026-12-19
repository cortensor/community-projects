"""The whole application on one machine, with no keys and no accounts.

    python -m examples.farmhand demo

Two services talk over OpenMinion A2A on 127.0.0.1: the field service (this process: an
outbox and its deliverer, standing where the staff's chat bot would) and the office
service (a child process: job store, worker, A2A endpoint, ledger). Staff messages come
from a script. The model is the offline stand-in, which fails a share of all requests on
purpose. Half way through, the office is killed with SIGKILL and started again.

What is real: OpenMinion agent turns, A2A over HTTP between two processes, the kill, the
SQLite files. What is stood in: the model (it answers from the fixtures), the chat (a
script instead of Telegram), the owner (a script decides the two approvals) and the waits
(a failed turn is tried again after 0.3 to 2 seconds instead of 5 seconds to 5 minutes, and
a job waiting for the owner is asked about every half second instead of every 10 minutes,
so the run fits in a minute).

It ends with the ledger and with checks computed from it. The exit code is 0 only when
every report that should be recorded is there exactly once and nothing else is.
"""

from __future__ import annotations

import json
import secrets
import socket
import sqlite3
import sys
import threading
import time
from pathlib import Path

from examples.farmhand import ledger
from examples.farmhand.office import METHOD
from examples.farmhand.reading import Event, ReportDraft, load_fixtures
from examples.farmhand.standin import reader
from examples.long_brief.profiles import PROFILES, build_home
from outlast.a2a_adapter import A2AClient
from outlast.backoff import Backoff
from outlast.deliverer import Deliverer, Outcome
from outlast.outbox import Outbox
from outlast.report import summarize
from outlast.store import JobStore
from outlast.testing import procs
from outlast.testing.stub_model import StubModel, StubReply

DAY = "2026-12-18"
FIELD, OFFICE = "field", "office"
FAIL_RATE = 0.5  # Cortensor's public Portal statistics for the week to 2026-12-17: 54% of requests failed
# The stand-in's first reader gets this one wrong on purpose: 4,800 where the message says 4,600.
MISREAD = {"m26": [{"kind": "sale", "crates": 18, "unit_price": 4800, "paid": True}]}
OWNER_SAYS = {"m01": True, "m26": False}  # the scripted owner: approve the deaths, deny the misreading

# (who, chat id, message id, fixture)
ACT_1 = [("Ada", 11, 1, "m02"), ("Ada", 11, 2, "m04"), ("Bayo", 12, 1, "m07"), ("Bayo", 12, 2, "m08")]
ACT_2 = [("Ada", 11, 3, "m11"), ("Bayo", 12, 3, "m14")]
ACT_3 = [("Ada", 11, 4, "m01"), ("Bayo", 12, 4, "m26"), ("Ada", 11, 5, "m13")]
MODEL_STEPS = ("read", "second_read")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Demo:
    def __init__(self, out: Path, *, fail_rate: float = FAIL_RATE, seed: int = 7, quiet: bool = False) -> None:
        self.out = out
        self.fail_rate = fail_rate
        self.seed = seed
        self.quiet = quiet
        self.began = time.monotonic()
        self.fixtures = {f["id"]: f for f in load_fixtures()}
        self.sent: dict[str, tuple[str, str]] = {}  # job key -> (who, fixture id)
        self.replies: dict[str, str] = {}  # job key -> the last thing staff were told
        self.requests = {"sent": 0, "failed": 0}
        self.kills = 0
        self.unfinished_at_kill = 0
        self.saved: dict[str, list[str]] = {}  # unfinished job -> its model turns saved when the office died
        self._lock = threading.Lock()
        self.office: procs.Proc | None = None

    # ---- output ---------------------------------------------------------------------------

    def say(self, who: str, text: str) -> None:
        if not self.quiet:
            print(f"{time.monotonic() - self.began:5.1f}s  {who:<12} {text}", flush=True)

    def head(self, text: str) -> None:
        if not self.quiet:
            print(f"\n== {text}", flush=True)

    # ---- the parts ------------------------------------------------------------------------

    def _script(self):
        texts = {self.fixtures[key]["text"]: events for key, events in MISREAD.items()}
        inner = reader(load_fixtures(), fail_rate=self.fail_rate, seed=self.seed, first=texts)

        def counted(body: dict) -> StubReply:
            reply = inner(body)
            with self._lock:
                self.requests["sent"] += 1
                self.requests["failed"] += reply.status >= 400
            return reply

        return counted

    def start_office(self) -> None:
        self.office = procs.spawn(
            [
                # faulthandler: if native code in the office crashes, its last words are a traceback
                sys.executable, "-X", "faulthandler", "-m", "examples.farmhand", "office", "--dir", str(self.out),
                "--port", str(self.port), "--retry-base", "0.3", "--retry-cap", "2", "--turn-timeout", "30",
            ],
            env={**self.env, "OUTLAST_A2A_TOKEN": self.token},
            timeout=60.0,
        )

    def send(self, who: str, chat: int, message: int, fixture: str) -> None:
        key = f"tg:{chat}:{message}"
        text = self.fixtures[fixture]["text"]
        self.say(f"{who}", f'"{text}"')
        new = self.box.submit(key, METHOD, {"text": text, "day": DAY, "reporter": who})
        self.sent[key] = (who, fixture)
        self.say(f"bot > {who}", "received ✅" if new else "already received, not sent twice")

    def on_final(self, key: str, outcome: Outcome) -> None:
        who, _ = self.sent[key]
        if outcome.state == "DONE":
            told = "recorded: " + "; ".join(outcome.result["lines"])
        elif (outcome.error or {}).get("reason") == "denied":
            told = "the owner checked this report and did not accept it. Nothing was recorded"
        elif (outcome.error or {}).get("reason") == "no farm event in the message":
            told = "I found no farm report in this message. Nothing was recorded"
        else:
            told = f"could not be recorded ({(outcome.error or {}).get('reason', outcome.state)}). Owner informed"
        self.replies[key] = told
        self.say(f"bot > {who}", told)

    def on_attention(self, key: str, state: str) -> None:
        who, _ = self.sent[key]
        told = "owner asked to check" if state == "PARKED" else f"needs the owner ({state})"
        self.replies[key] = told
        self.say(f"bot > {who}", told)

    def owner_decides(self) -> None:
        """The scripted owner answers every approval that is waiting, once the staff member
        has been told that the owner was asked."""
        for waiting in self.store.pending_approvals():
            row = self.box.get(waiting.job_key)
            if row is None or row.attention_notified != "PARKED":
                continue
            _, fixture = self.sent[waiting.job_key]
            approved = OWNER_SAYS[fixture]
            self.say("office", f'asks the owner about "{waiting.prompt["message"]}"')
            self.say("office", f"  reading: {'; '.join(waiting.prompt['reading'])}")
            for reason in waiting.prompt["reasons"]:
                self.say("office", f"  because: {reason}")
            self.store.decide(waiting.approval_id, approved, "owner")
            self.say("owner", "Approve ✅" if approved else "Deny ❌")

    def settled(self, keys) -> bool:
        return all(
            (row := self.box.get(key)) is not None and row.state in ("DONE", "REJECTED") and row.final_notified
            for key in keys
        )

    def wait(self, what: str, done, timeout: float = 120.0) -> None:
        deadline = time.monotonic() + timeout
        while not done():
            if time.monotonic() > deadline:
                raise TimeoutError(f"the demo waited {timeout:.0f}s for {what}\n{self.state_of_things()}")
            self.owner_decides()
            time.sleep(0.05)

    def state_of_things(self) -> str:
        """What each part was doing: the message of a wait that gave up, so that the reader
        can tell a slow machine from a broken service."""
        lines = []
        if self.office is not None:
            code = self.office.exit_code
            ended = "" if code is None else f" (ended by signal {-code})" if code < 0 else f" (exit code {code})"
            lines.append(
                f"office process {self.office.pid}: {'running' if self.office.alive() else 'not running' + ended}"
            )
            said = self.office.output().splitlines()
            fatal = next((n for n, line in enumerate(said) if "Fatal Python error" in line), None)
            said = said[-40:] if fatal is None else said[fatal:fatal + 40]
            lines += [f"  office said: {line}" for line in said] or ["  office said nothing"]
        lines.append(f"stand-in model: {self.requests['sent']} requests, {self.requests['failed']} failed on purpose")
        lines.append("reports the field service holds:")
        for key in self.sent:
            row = self.box.get(key)
            if row is not None:
                lines.append(
                    f"  {key}: {row.state}, sent to the office {row.submit_n} times, asked about {row.polls} times, "
                    f"{row.failures} failed calls, office says {row.worker_state or 'nothing yet'}"
                    + (f", error {json.dumps(row.error)[:300]}" if row.error else "")
                )
        lines.append("jobs the office holds:")
        for job in self.store.list_jobs():
            steps = ", ".join(f"{s.name} {s.state} after {s.attempts} tries" for s in self.store.steps(job.job_key))
            lines.append(f"  {job.job_key}: {job.state}; steps: {steps or 'none started'}")
            for event in self.store.events(job_key=job.job_key)[-4:]:
                lines.append(f"    {event.kind} {event.step or ''} {json.dumps(event.data)[:300]}")
        return "\n".join(lines)

    def a_first_reading_is_saved(self) -> bool:
        """Some job has its first reading checkpointed and is not finished yet."""
        for job in self.store.list_jobs(states=("RUNNING", "RETRY_WAIT", "ACCEPTED")):
            if any(row.name == "read" and row.state == "DONE" for row in self.store.steps(job.job_key)):
                return True
        return False

    # ---- the run --------------------------------------------------------------------------

    def run(self) -> int:
        self.out.mkdir(parents=True, exist_ok=True)
        self.token = secrets.token_hex(16)
        self.port = _free_port()
        with StubModel(script=self._script()) as stub:
            self.env = build_home(PROFILES["stub-portal"], self.out / "home", base_url=stub.url)
            self.head("Setting up")
            self.say("demo", f"stand-in model on {stub.url}: fails {self.fail_rate:.0%} of requests on purpose")
            self.say("demo", "OpenMinion 'cortensor-portal' preset: the SDK sends each request once, no retry")
            self.start_office()
            self.store = JobStore(self.out / "office.db")
            self.box = Outbox(self.out / "field.db", sender=FIELD)
            client = A2AClient(
                f"http://127.0.0.1:{self.port}", self.token, from_agent=FIELD, to_agent=OFFICE, timeout_ms=5000
            )
            deliverer = Deliverer(
                self.box, client, on_final=self.on_final, on_attention=self.on_attention,
                # A parked job is normally asked about every 10 minutes: a person may take hours.
                poll_backoff=Backoff(0.2, 1.0), slow_poll=0.5, tick_interval=0.05, seed=1,
            )
            deliverer.start()
            self.say("demo", f"office service up (pid {self.office.pid}), A2A on 127.0.0.1:{self.port}")
            try:
                self._acts()
            finally:
                deliverer.stop()
                if self.office is not None:
                    self.office.terminate()
                    if self.office.wait_exit(10.0) is None:
                        self.office.kill()
        try:
            return self._report()
        finally:
            self.store.close()
            self.box.close()

    def _acts(self) -> None:
        self.head("Act 1: four reports, then the office is killed in the middle of the work")
        for line in ACT_1:
            self.send(*line)
        self.wait("a first reading to be saved", self.a_first_reading_is_saved)
        self.office.kill()
        self.kills += 1
        jobs = self.store.list_jobs()
        for job in jobs:
            if job.state not in ("DONE", "REJECTED"):
                self.saved[job.job_key] = [
                    row.name for row in self.store.steps(job.job_key)
                    if row.state == "DONE" and row.name in MODEL_STEPS
                ]
        self.unfinished_at_kill = len(self.saved)
        saved = sum(map(len, self.saved.values()))
        self.say("demo", f"office killed with SIGKILL (pid {self.office.pid}): {self.unfinished_at_kill} of "
                         f"{len(jobs)} jobs it holds are unfinished; model turns they had already saved: {saved}")

        self.head("Act 2: staff keep reporting while the office is down")
        for line in ACT_2:
            self.send(*line)
        time.sleep(1.0)
        self.start_office()
        self.say("demo", f"office started again (pid {self.office.pid})")
        self.send("Ada", 11, 2, "m04")  # the chat app delivers one message a second time
        self.wait("the first six reports", lambda: self.settled(list(self.sent)))

        self.head("Act 3: a report the owner must see, a misreading, and a greeting")
        for line in ACT_3:
            self.send(*line)
        self.wait("the last three reports", lambda: self.settled(list(self.sent)))

    # ---- the report ---------------------------------------------------------------------

    def _repeated_after_kill(self) -> int:
        """Of the model turns saved when the office died, how many answered a second time."""
        repeated = 0
        for key, names in self.saved.items():
            answered = [
                e.step for e in self.store.events(job_key=key) if e.kind == "agent_turn" and e.data.get("ok")
            ]
            repeated += sum(max(0, answered.count(name) - 1) for name in names)
        return repeated

    def _report(self) -> int:
        db = self.out / "office.db"
        found = verdict(db, self.sent)
        summary = summarize(db)
        turns = summary["turns"]
        saved = sum(map(len, self.saved.values()))
        repeated = self._repeated_after_kill()
        self.result = {
            **{name: found[name] for name in ("ok", "should", "lost", "wrong", "extra")},
            "sent": len(self.sent), "ledger_rows": len(found["table"]),
            "requests": dict(self.requests), "turns": {"attempted": turns["attempted"], "ok": turns["ok"]},
            "kills": self.kills, "unfinished_at_kill": self.unfinished_at_kill,
            "saved_at_kill": saved, "repeated_after_kill": repeated,
            "turns_not_repeated": summary["turns_not_repeated"], "replies": dict(self.replies),
        }
        problems = failures(found, repeated)
        self.result.update(owner=found["owner"], failures=problems)
        if self.quiet:
            return 1 if problems else 0

        self.head("The ledger")
        print(f"  {'job':<10} {'event':<11} {'pen':>3} {'qty':>4} {'price':>6} {'amount':>8}  {'customer':<12} {'paid':<5} reading")
        for key, kind, pen, quantity, price, amount, customer, paid, reading in found["table"]:
            cells = [("" if v is None else v) for v in (pen, quantity, price, amount)]
            paid = "" if paid is None else ("yes" if paid else "no")
            print(f"  {key:<10} {kind:<11} {cells[0]:>3} {cells[1]:>4} {cells[2]:>6} {cells[3]:>8}  {customer or '':<12} {paid:<5} {reading}")
        print()
        print("  " + ledger.render_today(found["totals"], found["debts"]).replace("\n", "\n  "))

        self.head("What happened")
        failed = self.requests["failed"]
        for line in (
            f"reports sent by staff: {len(self.sent)} (one of them delivered twice)",
            f"reports that should be in the ledger: {found['should']}; there exactly once and as written: "
            f"{found['should'] - found['lost'] - found['wrong']}; lost: {found['lost']}; wrong: {found['wrong']}; "
            f"recorded but should not be: {found['extra']}",
            f"model requests: {self.requests['sent']} sent, {failed} failed on purpose "
            f"({failed / max(1, self.requests['sent']):.0%}); agent turns: {turns['attempted']} tried, "
            f"{turns['ok']} answered",
            f"office killed {self.kills} time with {self.unfinished_at_kill} jobs unfinished; model turns they "
            f"had already saved: {saved}; of those, run again after the restart: {repeated}",
            f"over the whole run, checkpoints saved {summary['turns_not_repeated']} turns that a script starting "
            "again from the top after each failure would have run again",
            f"owner asked {found['owner']['asked']} times: {found['owner']['approved_recorded']} approved and "
            f"recorded, {found['owner']['denied_not_recorded']} denied and not recorded",
        ):
            print(f"  {line}")
        if problems:
            print("\n  FAIL: " + "; ".join(problems) + ".")
        else:
            print("\n  PASS: every report is in the ledger exactly once, or not at all, as it should be; what the "
                  "owner\n  decided is what was recorded; no model turn saved before the kill ran again.")
        print(f"  Files: {self.out}")
        print(f"  Jobs, steps and turns of this run: uv run python -m outlast report {db}")
        return 1 if problems else 0


def failures(found: dict, repeated: int) -> list[str]:
    """Why the demo does not pass, from the verdict on the ledger and the count of model
    turns that ran a second time after the kill. Empty when it passes."""
    problems = []
    if found["lost"] or found["wrong"] or found["extra"]:
        problems.append("the ledger does not match what was sent")
    if not found["owner"]["ok"]:
        problems.append("what the owner decided is not what the ledger shows")
    if repeated:
        problems.append(f"{repeated} model turn saved before the kill ran again after the restart")
    return problems


def expected_rows(sent: dict[str, tuple[str, str]]) -> dict[str, list[tuple]]:
    """The ledger rows each sent message should have left: its fixture's events, or none
    for the report the owner denied and for the greeting."""
    fixtures = {f["id"]: f for f in load_fixtures()}
    expected = {}
    for key, (who, fixture) in sent.items():
        events = [] if OWNER_SAYS.get(fixture) is False else fixtures[fixture]["events"]
        draft = ReportDraft(events=[Event(**e) for e in events])
        rows = ledger.rows_for(key, draft, day=DAY, reading="", reporter=who, at=0.0)
        expected[key] = [row[3:10] for row in rows]  # kind, pen, quantity, unit_price, amount, customer, paid
    return expected


def verdict(db: Path, sent: dict[str, tuple[str, str]]) -> dict:
    """Compare the ledger in `db` with what `sent` says it should hold.

    `lost` counts reports that should be there and have no row, `wrong` reports whose rows
    are not exactly their events (a changed number, a missing or a doubled event), and
    `extra` reports with rows that should have none. `owner` is counted from the approvals
    the office stored. `ok` only when all three are zero and the owner's decisions match.
    """
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        table = conn.execute(
            "SELECT job_key, kind, pen, quantity, unit_price, amount, customer, paid, reading "
            "FROM farm_ledger ORDER BY id"
        ).fetchall()
        totals, debts = ledger.today(conn, DAY), ledger.owing(conn)
        decided = dict(conn.execute("SELECT job_key, state FROM approvals").fetchall())
    finally:
        conn.close()
    found: dict[str, list[tuple]] = {}
    for key, *rest in table:
        found.setdefault(key, []).append(tuple(rest[:7]))
    expected = expected_rows(sent)
    lost = sum(1 for key, rows in expected.items() if rows and key not in found)
    wrong = sum(
        1 for key, rows in expected.items()
        if rows and key in found and sorted(found[key], key=repr) != sorted(rows, key=repr)
    )
    extra = sum(1 for key in found if not expected.get(key))
    # The owner: asked about exactly the reports the script says, and each one is in the
    # ledger if and only if the stored decision is APPROVED.
    scripted = {key: OWNER_SAYS[fixture] for key, (_, fixture) in sent.items() if fixture in OWNER_SAYS}
    owner = {
        "asked": len(decided),
        "approved_recorded": sum(1 for key, state in decided.items() if state == "APPROVED" and key in found),
        "denied_not_recorded": sum(1 for key, state in decided.items() if state == "DENIED" and key not in found),
    }
    owner["ok"] = (
        set(decided) == set(scripted)
        and all(decided[key] == ("APPROVED" if yes else "DENIED") for key, yes in scripted.items())
        and owner["approved_recorded"] + owner["denied_not_recorded"] == len(decided)
    )
    return {
        "ok": lost == 0 and wrong == 0 and extra == 0 and owner["ok"],
        "should": sum(1 for rows in expected.values() if rows),
        "lost": lost, "wrong": wrong, "extra": extra, "owner": owner,
        "table": table, "totals": totals, "debts": debts,
    }


def run(out: Path, *, fail_rate: float = FAIL_RATE, seed: int = 7, quiet: bool = False) -> Demo:
    demo = Demo(out, fail_rate=fail_rate, seed=seed, quiet=quiet)
    try:
        demo.code = demo.run()
    finally:
        procs.kill_all()
    return demo
