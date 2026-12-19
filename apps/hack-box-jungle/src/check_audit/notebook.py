"""What the AI does with the whole pile: see which notes tell the same problem.

Every tool writes in its own words, so code cannot compare the sentences. The model says which ones
are the same and writes one line with what all of them said. The list keeps one line for each problem.
What each tool wrote stays under that line, so nothing is lost.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock, Thread

from openminion import Agent, ProviderError, TurnTimeoutError, tool

from . import quiet  # noqa: F401  (turns off a model call that loses finished answers)
from .catalog import GOALS
from .models import Finding, ReviewedFinding, Severity

ORDER: dict[Severity, int] = {"critical": 0, "high": 1, "medium": 2, "low": 3}
# Two models work in turns, each on what it does well.
# The comparer is fast with short questions and got lost with the whole list. So it sees one new note
# and the list, says one number, and forgets. It needs no tool for that.
# The hands then write one line for each group, with a tool.
# If somebody does not answer, the report comes out with its repeated lines, and the waiting line tries
# again later, when it has nothing else to do (see jobs.py). What was answered is remembered.
QUESTION_SECONDS = 130
COMPARE_SECONDS = 600
COMPARE_AT_ONCE = 2
MAX_QUESTIONS = 24
HANDS_SECONDS = 300
PAUSE_SECONDS = 25
# When each asker begins. Silence does not say if a model is thinking or lost, so the question goes out
# again. Not more than twice: a question we leave behind keeps one of the few places of the model.
HANDS_STARTS = (0, 150)
Groups = list[tuple[set[int], str]]
MAX_LISTED = 25
_PACK = {goal.id: goal.pack for goal in GOALS.values()}
COMPARER = "comparer.json"  # its config sits next to the main one

_TASK = (
    'Inside its arguments, task_update is exactly: {"operation": "start", "expected_revision": 0, '
    '"user_quote": "Read the notebook.", "objective": "Read the notebook."}'
)


def mend(config_path: str, deep: bool = False) -> list[str]:
    """Set aside a state file of OpenMinion that is no longer a database, so that it makes a new one.

    ``brain.db`` was left like that twice on the live page, and every turn failed until the file was
    moved. Nothing we need lives there: each question gets a new agent. ``deep`` also reads every page,
    for damage that the first one does not show.

    The files are only opened through SQLite. Opening one with ``open()`` and closing it would drop
    the locks that SQLite holds on it for the agents that are working, and that damages a database.
    """

    moved = []
    for file in sorted(Path(config_path).resolve().parent.rglob("*.db")):
        try:
            link = sqlite3.connect(f"file:{file}?mode=ro", uri=True, timeout=5)
            try:
                link.execute("PRAGMA schema_version").fetchone()
                damaged = deep and link.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            finally:
                link.close()
        except sqlite3.OperationalError:
            continue  # busy, locked or not there any more: not ours to judge
        except sqlite3.DatabaseError:
            damaged = True
        if not damaged:
            continue
        stamp = time.strftime("%Y%m%d-%H%M%S")
        for extra in ("", "-wal", "-shm", "-journal"):
            part = file.with_name(file.name + extra)
            if part.exists():
                part.replace(part.with_name(f"{part.name}.damaged-{stamp}"))
        moved.append(str(file))
        print(f"Set aside a damaged state file: {file}", file=sys.stderr, flush=True)
    return moved


def _turn(
    name: str, instructions: str, message: str, buttons: list[Callable], done: Event, config_path: str,
    read: Callable[[str], None], seconds: float, starts: tuple[int, ...],
) -> bool:
    """One question, asked again until ``done`` or until the time is over.

    Sometimes a model writes the right answer as text and never presses the button. ``read`` gets
    that text, and puts it through the same checks.
    """

    end = time.monotonic() + seconds

    def ask(wait: float) -> None:
        done.wait(wait)
        pause = PAUSE_SECONDS
        while not done.is_set() and time.monotonic() < end:
            started = time.monotonic()
            try:
                with Agent(config_path=config_path, name=name, instructions=instructions, tools=buttons) as agent:
                    # All the time that is left: OpenMinion asks again inside a turn, and with a shorter
                    # limit we lost a right answer by 21 seconds.
                    result = agent.run(message, timeout_seconds=max(1, end - started), cancel_event=done)
                if not done.is_set():
                    read(result.text or "")
            except (ProviderError, TurnTimeoutError, RuntimeError):
                pass
            except Exception as error:  # noqa: BLE001  (a turn that breaks must not end the asker)
                print(f"{name}: the turn broke with {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                if isinstance(error, sqlite3.DatabaseError) and not isinstance(error, sqlite3.OperationalError):
                    mend(config_path, deep=True)
            if time.monotonic() - started < PAUSE_SECONDS:
                done.wait(pause)
                pause = min(pause * 2, 120)  # do not spend the quota knocking on a full door

    askers = [Thread(target=ask, args=(wait,), name=f"asker-{n}", daemon=True) for n, wait in enumerate(starts)]
    for asker in askers:
        asker.start()
    done.wait(seconds)
    answered = done.is_set()
    done.set()  # the others stop by themselves
    for asker in askers:
        asker.join(10)
    return answered


def _row(item: ReviewedFinding) -> str:
    finding = item.finding
    return f"{item.number}. [{finding.tool}] {finding.file}, line {finding.line}: {finding.title[:260]}"


def join_same(items: list[ReviewedFinding], config_path: str) -> tuple[list[ReviewedFinding], bool]:
    """Put together the notes that tell the same problem. All the text of each tool is kept.

    The second value is False when a model did not answer, so it is worth trying again.
    """

    if len({i.finding.tool for i in items}) < 2:
        return items, True
    mend(config_path)
    comparer = Path(config_path).with_name(COMPARER)
    if comparer.is_file():
        groups, complete = _compare_each(items, str(comparer))
        if groups:
            groups, written = _write_lines(items, groups, config_path)
            complete = complete and written
    else:
        groups, complete = _compare_all(items, config_path)
    gone: set[int] = set()
    for numbers, line in groups:
        same = [i for i in items if i.number in numbers and i.number not in gone]
        if len({i.finding.tool for i in same}) < 2:
            continue  # two warnings of one tool are two problems: the tool already told them apart
        # The worst one leads, and among equals the one that says more.
        same.sort(key=lambda i: (ORDER[i.finding.tool_severity], -len(i.finding.title + i.finding.fix)))
        first, rest = same[0], same[1:]
        first.also = [i.finding for i in rest]
        line = _without_place(line, same)
        first.joined = line if _only_from(line, same) else ""
        if not first.finding.fix:
            first.finding.fix = next((i.finding.fix for i in rest if i.finding.fix), "")
        gone |= {i.number for i in rest}
    return [i for i in items if i.number not in gone], complete


def _compare_all(items: list[ReviewedFinding], config_path: str) -> tuple[Groups, bool]:
    """With one model only: it sees the list in parts, and both compares and writes."""

    # Notes about the same file or page go side by side, so they fall in the same part.
    near = sorted(items, key=lambda i: (i.finding.file.split("?")[0], i.finding.line, i.number))
    groups: Groups = []
    for start in range(0, len(near), MAX_LISTED):
        batch = near[start : start + MAX_LISTED]
        if len({i.finding.tool for i in batch}) < 2:
            continue
        found = _ask_same(batch, config_path)
        if found is None:
            return groups, False  # the next part would wait for nothing
        groups += found
    return groups, True


def _can_match(a: Finding, b: Finding) -> bool:
    """Is the question worth asking? Two tools, and the same file, or a page and the code behind it."""

    if a.tool == b.tool:
        return False
    page, other = (a, b) if _PACK.get(a.goal) == "outside" else (b, a)
    if _PACK.get(page.goal) == "outside":
        # A protection that the browser misses is a setting of the server, never a line of code.
        header = page.goal == "headers" or (page.goal == "wapiti" and GOALS["wapiti"].blade_of(page.rule) == "wapiti.browser")
        return _PACK.get(other.goal) in ({"outside"} if header else {"outside", "code"})
    return a.file == b.file


_answers: dict[str, int] = {}  # what the comparer already said, so that a second try goes on from there


def _compare_each(items: list[ReviewedFinding], config_path: str) -> tuple[Groups, bool]:
    """One note against the list, then the next one, with a fresh mind each time."""

    asks: list[tuple[ReviewedFinding, list[ReviewedFinding]]] = []
    tools = sorted({i.finding.tool for i in items}, key=lambda t: -sum(i.finding.tool == t for i in items))
    ordered = [i for t in tools for i in items if i.finding.tool == t]
    for place, note in enumerate(ordered):
        listed = [i for i in ordered[:place] if _can_match(note.finding, i.finding)]
        if listed:
            asks.append((note, listed[:MAX_LISTED]))
    asks.sort(key=lambda ask: ORDER[ask[0].finding.tool_severity])
    end = time.monotonic() + COMPARE_SECONDS
    with ThreadPoolExecutor(COMPARE_AT_ONCE) as pool:
        said = list(pool.map(lambda ask: _which(*ask, config_path, end), asks[:MAX_QUESTIONS]))
    home: dict[int, int] = {}

    def root(number: int) -> int:
        while number in home:
            number = home[number]
        return number

    for (note, _), number in zip(asks, said, strict=False):
        if number and root(number) != root(note.number):
            home[root(note.number)] = root(number)
    groups: dict[int, set[int]] = {}
    for item in items:
        groups.setdefault(root(item.number), set()).add(item.number)
    return [(numbers, "") for numbers in groups.values() if len(numbers) > 1], None not in said


def _which(note: ReviewedFinding, listed: list[ReviewedFinding], config_path: str, end: float) -> int | None:
    """The number of the same problem in the list, 0 if it is new, or None if nobody answered."""

    def text(item: ReviewedFinding) -> str:
        return f"{item.finding.file}: {item.finding.title[:260]}"

    rows = "\n".join(f"{n}. {text(i)}" for n, i in enumerate(listed, 1))
    question = (
        f"A list of security problems of one app:\n{rows}\n\nNew note: {text(note)}\n\n"
        "Which number of the list is the same problem as the new note? "
        "Answer with the number only, or 0 if none is."
    )
    answer: list[int] = [_answers[question]] if question in _answers else []

    def read(reply: str) -> None:
        numbers = {int(n) for n in re.findall(r"\d+", reply)}
        if len(numbers) == 1 and (number := numbers.pop()) <= len(listed):
            answer.append(number)
            done.set()

    while not answer and (left := end - time.monotonic()) > 5:
        done = Event()
        _turn(
            "comparer", "You compare notes from security tools. Answer with one number and nothing else.",
            question, [], done, config_path, read, min(QUESTION_SECONDS, left), (0,),
        )
    if not answer:
        return None
    if len(_answers) > 5000:
        _answers.clear()
    _answers[question] = answer[0]
    return listed[answer[0] - 1].number if answer[0] else 0


def _without_place(line: str, same: list[ReviewedFinding]) -> str:
    """A model likes to start with "app.py, line 3:", like the rows it was given. The report already says where."""

    for item in same:
        place = re.match(rf"\s*{re.escape(item.finding.file)}(?:,? lines? [\d, ]+)?\s*:\s*", line)
        if place and line[place.end():].strip():
            rest = line[place.end():].strip()
            return rest[:1].upper() + rest[1:]
    return line


def _only_from(line: str, same: list[ReviewedFinding]) -> bool:
    """A name with a number in it (a version, a CVE, a path) must come from one of the tools."""

    said = " ".join(f"{i.finding.title} {i.finding.fix} {i.finding.file} {i.finding.line}" for i in same).lower()
    return bool(line) and all(word.strip(".,:;'\"`()").lower() in said for word in line.split() if re.search(r"\d", word))



class _Sheet:
    """One answer, and the checks it has to pass whichever way a model sends it."""

    def __init__(self, known: set[int]) -> None:
        self.known, self.groups, self.done, self._one = known, [], Event(), Lock()
        self.answered = False

    def check(self, groups: list[list[int]], lines: list[str]) -> str:
        used: set[int] = set()
        clean: Groups = []
        for place, numbers in enumerate(groups):
            wanted = set(numbers)
            if not wanted <= self.known or wanted & used:
                return "Rejected: use only numbers from the list, and each number once."
            used |= wanted
            if len(wanted) > 1:
                line = " ".join(lines[place].split()) if place < len(lines) else ""
                clean.append((wanted, line[:400]))
        with self._one:  # two askers may finish together, and only the first one counts
            if not self.done.is_set():
                self.groups, self.answered = clean, True
                self.done.set()
        return "Saved. Reply: done."

    def read(self, text: str) -> None:
        try:
            data = json.loads(text[text.find("{") : text.rfind("}") + 1])
            groups = [[int(n) for n in row] for row in data["groups"]]
            self.check(groups, [str(line) for line in data.get("lines", [])])
        except (ValueError, KeyError, TypeError, AttributeError):
            pass


_RULES = (
    "Read the notebook.\nDifferent tools looked at the same project and each wrote in its own words.\n"
    "Group the numbers that ask for the SAME change. Near topics are not the same problem.\n"
    "Some tools read the code and others visit the pages, so one problem can be seen from both sides.\n"
    "Use only groups of two or more. Leave out the notes that are alone.\n"
    "For each group write one line that has every detail of its notes and adds nothing new.\n"
    "Example: '1. Error in funds' and '2. Error in funds and payment' are the same, so "
    "groups [[1, 2]] and lines ['Error in funds and payment'].\n\n"
)


def _ask_same(group: list[ReviewedFinding], config_path: str) -> Groups | None:
    rows = "\n".join(map(_row, group))
    return _press(f"{_RULES}{rows}", {i.number for i in group}, config_path)


_lines: dict[str, Groups] = {}


def _write_lines(items: list[ReviewedFinding], groups: Groups, config_path: str) -> tuple[Groups, bool]:
    """The comparer decided what is the same. The hands only write one line for each group."""

    wanted = {n for numbers, _ in groups for n in numbers}
    rows = "\n".join(_row(i) for i in items if i.number in wanted)
    sent = json.dumps([sorted(numbers) for numbers, _ in groups])
    question = (
        "Read the notebook.\nThe notes of each group tell the same problem in the words of different tools.\n"
        "Send the same groups, and for each one a line that has every detail of its notes and adds nothing new.\n"
        "Example: 'Error in funds' and 'Error in funds and payment' become 'Error in funds and payment'.\n\n"
        f"{rows}\n\nGroups: {sent}"
    )
    written = _lines[question] if question in _lines else _press(question, wanted, config_path)
    if written is not None:
        if len(_lines) > 500:
            _lines.clear()
        _lines[question] = written
    lines = {frozenset(numbers): line for numbers, line in written or []}
    return [(numbers, lines.get(frozenset(numbers), "")) for numbers, _ in groups], written is not None


def _press(message: str, known: set[int], config_path: str) -> Groups | None:
    """Ask the model with hands, until it presses the button or the time is over."""

    sheet = _Sheet(known)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def submit_groups(groups: list[list[int]], lines: list[str]) -> str:
        """Write in the list the groups of numbers that tell the same problem, and one line for each group."""

        return sheet.check(groups, lines)

    _turn(
        "hands",
        f"You keep the list of a security report. Call the function submit_groups once. It is the only function.\n{_TASK}",
        message, [submit_groups], sheet.done, config_path, sheet.read, HANDS_SECONDS, HANDS_STARTS,
    )
    return sheet.groups if sheet.answered else None


def pile(findings: list) -> list[ReviewedFinding]:
    """One item for each rule in each file. This is the only joining that code does by itself."""

    seen: dict[str, ReviewedFinding] = {}
    for finding in findings:
        key = json.dumps([finding.goal, finding.rule, finding.file])
        if finding.goal in {"gitleaks", "trivy-secrets", "osv"}:
            key += f":{finding.line}:{finding.title}"  # every key and every library counts
        if key in seen:
            if finding.line not in seen[key].lines:
                seen[key].lines.append(finding.line)
            continue
        seen[key] = ReviewedFinding.model_construct(
            finding=finding, review=None, number=0, lines=[finding.line], also=[]
        )
    items = sorted(seen.values(), key=lambda i: ORDER[i.finding.tool_severity])
    for number, item in enumerate(items, 1):
        item.number = number
    return items
