"""fixwatch ask: one short question to an OpenMinion agent over stored results, answer checked in plain code.

ask       OpenMinion's own issues. The agent has a single READ_ONLY tool (read_result, shared with summarize). Its one-line
          answer is kept only if summarize.validate finds every version and PR in it in the results for that issue.
ask_scan  any package: "I am on 8.3.0, does this bug hit me?" over a saved scan. Plain code works the answer out from the
          scan too, and the agent's line is kept only if the two are the same.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from openminion import Agent, ProviderError, tool

from .extract import TASK_REFUSED, USAGE_KEYS, add_usage, scrub
from .lease import hold_turns_longer
from .project import FINAL, broke_in
from .review import configured_model
from .summarize import load_facts, make_tools, validate

INSTRUCTIONS = """You answer questions about Fixwatch results. Call read_result for the issue, then reply with
one line in this form, then the status line the SDK asks for, and nothing else:
- #<issue>: first wheel <version>; accepted fix #<pr>[, #<pr>]; BUG on <version or range>
<finalization_status>{"status":"final_answer","reasoning":"answered from read_result"}</finalization_status>
Copy every number from the tool result. Never invent a fact. If you are asked for a `final_answer`, copy the line that
starts with "- #" into it unchanged.
If a tool has a `task_update` argument, `objective` is required in it. On your first call send exactly:
{"operation": "start", "expected_revision": 0, "objective": "Answer the question", "user_quote": "Which wheel first shows the fix"}"""
QUESTION = ("Which wheel first shows the fix for #{0}, what is its accepted fix, and "
            "where does the BUG control show?")


def answer_line(reply: str, issue: int | str) -> str:
    """The reply's line about the issue, put in the digest's '- #N:' form so validate can check it."""
    for line in reply.splitlines():
        for tag in (f"#{issue}:", f"#{issue} "):  # models sometimes prefix the line, e.g. "openminion: - #384: ..."
            i = line.find(tag)
            if i >= 0:
                return "- " + line[i:].strip()
    return ""


def run_question(agent, question: str, calls: list, usage: dict, failures: list, say, **run_args):
    """One question, sent again after a provider error or when the SDK turned the first tool call down."""
    for left in (3, 2, 1, 0):
        try:
            result = agent.run(question, timeout_seconds=1800, **run_args)
        except ProviderError as e:  # the SDK never retries the Cortensor Portal; the only tool here is read-only
            failures.append(f"provider error: {e.code}")
            if not left or e.code == "AUTH_ERROR":
                raise
            say(f"provider error {e.code}, sending the question again in 20 s")
            time.sleep(20)
            continue
        add_usage(usage, result.stats)
        if not left or calls or TASK_REFUSED not in result.text:
            break
        failures.append("the SDK turned the first tool call down")
        say("the SDK turned the first tool call down before it ran, sending the question again")
    return result


def ask(issue: int, agent_id: str | None = None, say=print) -> dict:
    facts = load_facts()
    if issue not in facts:
        raise SystemExit(f"#{issue} has no shipped golden result")
    calls: list[str] = []
    read_result, _, _ = make_tools(facts, [], calls)
    t0, reply, usage = time.time(), "", {k: 0 for k in USAGE_KEYS}
    hold_turns_longer()
    say(f"agent: OpenMinion Agent, one READ_ONLY tool (read_result)   question: #{issue}")
    try:
        with Agent(instructions=INSTRUCTIONS, tools=[read_result], agent_id=agent_id,
                   session_id=f"fixwatch-ask-{issue}-{time.time_ns()}") as agent:
            reply = run_question(agent, QUESTION.format(issue), calls, usage, [], say).text
    except ProviderError as e:
        reply = f"provider error: {e.code}"
    except Exception as e:  # report a crash inside the turn instead of hiding it
        reply = f"error: {type(e).__name__}: {e}"
    say(f"tool calls: {', '.join(calls) or 'none'}")
    say(f"model answer: {scrub(reply).strip()}")
    line = answer_line(reply, issue)
    reasons = validate(line, facts, [issue]) if line else ["no '#N:' line in the reply"]
    status = "ACCEPTED" if not reasons else "REJECTED"
    say(f"check against results/golden/{issue}.json: {status}" + (f" ({'; '.join(reasons)})" if reasons else ""))
    secs = round(time.time() - t0, 1)
    say(f"{usage['llm_calls'] or '?'} LLM calls, {secs} s")
    return {"issue": issue, "status": status, "reasons": reasons, "reply": scrub(reply), "tool_calls": calls,
            "seconds": secs}


EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "results"
SCAN_INSTRUCTIONS = """Does a bug hit the release someone uses? Call read_scan(version=<that release>), then reply with one line in this form, then the
status line the SDK asks for, and nothing else:
- #<issue>: <version> is <affected|not affected|not tested>; broke in <version|unknown>; move to <version|none>
<finalization_status>{"status":"final_answer","reasoning":"answered from read_scan"}</finalization_status>
Copy the row read_scan returns word for word, never guess. not tested means nobody ran that release, so it stays not tested even when
the releases before and after it are known. For every other release you are asked about, call read_scan again with that release. If you are asked for a `final_answer`, copy the line into it unchanged.
If a tool has a `task_update` argument, `objective` is required in it. On your first call send exactly:
{"operation": "start", "expected_revision": 0, "objective": "Answer the question", "user_quote": "does it have the bug"}"""
LINE_AGAIN = "Do not call any tool. From the scan in this conversation, reply with the one line about #{0} and {1} in the form you were given."
SCAN_QUESTION = "I use {0} {1}: does it have the bug from issue #{2}, which release broke it, and which release should I move to?"
FOLLOW_UP = ("And if I use {0} instead? Call read_scan with version {0}, then "
             "reply with the one line about #{1} and {0} in the same form.")
ROW = "#{}: {} is {}; broke in {}; move to {}"
SCAN_LINE = re.compile(r"- #(\S+): (\S+) is (affected|not affected|not tested); broke in (\S+); move to (\S+?)\.?")


def find_scan(package: str, issue: str, out: Path) -> Path:
    """The user's own scan first, then the ones in examples/. Names are compared, never joined into a path."""
    for root in (out, EXAMPLES):
        for p in sorted(root.glob("*/*.json")):
            if p.parent.name.lower() == package.lower() and p.stem == issue:
                return p
    raise SystemExit(f"no saved scan of {package} #{issue} in {out}: run `fixwatch scan` or `fixwatch issue` first")


def scan_facts(rec: dict) -> dict:
    """What the stored scan shows, as plain code reads it."""
    row = rec["outcome"]
    on = {o: [v for v, x in row.items() if x == o] for o in ("BUG", "FIXED")}
    after = [v for v in row if not on["BUG"] or list(row).index(v) > list(row).index(on["BUG"][-1])]  # a bug can come back
    return {"package": rec["package"], "bug_on": ", ".join(on["BUG"]), "fixed_on": ", ".join(on["FIXED"]), "broke_in": broke_in(row),
            "first_release_without_the_bug": next((v for v in after if row[v] == "FIXED"), None)}


def expected(facts: dict, issue: str, version: str) -> tuple:
    state = next((s for s, k in (("affected", "bug_on"), ("not affected", "fixed_on")) if version in facts[k].split(", ")), "not tested")
    move = facts["first_release_without_the_bug"] if state == "affected" else None
    return issue, version, state, facts["broke_in"] or "unknown", move or "none"


def check_scan_line(line: str, want: tuple) -> list[str]:
    m = SCAN_LINE.fullmatch(line.split("<")[0].strip())
    if not m:
        return ["the reply is not one line in the form that was asked for"]
    names = ("issue", "version", "answer", "broke in", "move to")
    return [f"{n}: {got}, the scan says {w}" for n, got, w in zip(names, m.groups(), want) if got != w]


def ask_scan(package: str, issue: str, version: str, out: Path, agent_id: str | None = None, say=print, then=()) -> list[dict]:
    """One answer for `version`, then one for each release in `then`, asked on the same thread.

    The tool hands the agent the finished row of the release it asks for: the agent looks it up and reports it, it does not work it
    out. Given the whole scan instead, gpt-4.1-mini got 0 of 8 unscanned releases right (measure/ask-openai/ask.jsonl).
    """
    for v in (version, *then):
        if not FINAL.fullmatch(v):
            raise SystemExit(f"not a release number: {v!r}")
    path = find_scan(package, issue, out)
    rec = json.loads(path.read_text(encoding="utf-8"))
    if "outcome" not in rec:
        raise SystemExit(f"{path} has no scan: the gate refused that check")
    facts, calls, answers, thread, read = scan_facts(rec), [], [], {}, set()  # read: the releases the agent looked up

    @tool(min_scope="READ_ONLY", idempotent=True,
          description="What the stored scan for this issue says about one release. version: the release, for example 1.2.3.")
    def read_scan(version: str) -> dict:
        calls.append(f"read_scan({version})")
        if not FINAL.fullmatch(version):
            return {"error": "version must be one release number, for example 1.2.3"}
        read.add(version)
        return {"package": rec["package"], "row": ROW.format(*expected(facts, issue, version))}

    hold_turns_longer()
    say(f"agent: OpenMinion Agent, one READ_ONLY tool (read_scan)   question: {rec['package']} {version}, #{issue}")
    with Agent(instructions=SCAN_INSTRUCTIONS, tools=[read_scan], agent_id=agent_id,
               session_id=f"fixwatch-ask-{issue}-{time.time_ns()}") as agent:
        for v in (version, *then):
            calls.clear()
            t0, failures, usage = time.time(), [], {k: 0 for k in USAGE_KEYS}
            question = FOLLOW_UP.format(v, issue) if thread else SCAN_QUESTION.format(rec["package"], v, issue)
            follow_up = bool(thread)
            try:
                result = run_question(agent, question, calls, usage, failures, say, **thread)
                thread = {"thread_id": result.thread_id}
                reply = result.text
                if v in read and not answer_line(reply, issue):
                    # the SDK swaps the answer of a tool turn for "closure judgment unavailable" when its judge fails; the
                    # thread keeps the scan, so the line is asked for once more without a tool
                    failures.append(f"no answer line: {scrub(reply).strip()[:200]}")
                    say("the SDK dropped the answer, asking for it again on the same thread")
                    result = agent.run(LINE_AGAIN.format(issue, v), timeout_seconds=1800, **thread)
                    add_usage(usage, result.stats)
                    reply = result.text
            except ProviderError as e:
                reply = f"provider error: {e.code}"
            except Exception as e:  # report a crash inside the turn instead of hiding it
                reply = f"error: {type(e).__name__}: {e}"
            line = answer_line(reply, issue)
            want = expected(facts, issue, v)
            reasons = check_scan_line(line, want)
            if v not in read:
                reasons.append(f"the agent never looked up {v} in the scan")
            status = "REJECTED" if reasons else "ACCEPTED"
            say(f"model answer: {scrub(line or reply).strip()}")
            say(f"check against {path.name}: {status}" + (f" ({'; '.join(reasons)})" if reasons else ""))
            if reasons:
                say(f"the scan itself says: {ROW.format(*want)}")
            got = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "package": rec["package"], "issue": issue, "version": v,
                   "follow_up": follow_up, "status": status, "reasons": reasons, "reply": scrub(reply), "tool_calls": list(calls),
                   "failures": failures, "model": configured_model(agent_id), "usage": usage, "seconds": round(time.time() - t0, 1)}
            out.mkdir(parents=True, exist_ok=True)
            with (out / "ask.jsonl").open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(got, ensure_ascii=False) + "\n")
            answers.append(got)
            if not thread:
                break  # nothing to follow up on
    return answers
