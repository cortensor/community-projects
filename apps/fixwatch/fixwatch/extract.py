"""Extractor agent: issue prose -> a check script that follows the exit-code contract.

The agent writes a script and must run it with the `try_check` tool on the version
the bug was reported against. `try_check` runs untrusted code taken from a public
issue, so it is a dangerous tool behind approval. Fixwatch records every call and
accepts a script only if a recorded run of that exact script exited 1 on the
reported version: the model's own claim of success is never used.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Literal, Optional

from openminion import Agent, ProviderError, tool
from pydantic import BaseModel

from . import runner
from .verdict import vkey

ROOT = Path(__file__).resolve().parent.parent
APPROVED = ROOT / ".fixwatch" / "approved.json"
TRACES = ROOT / "data" / "traces"
RELEASES = json.loads((ROOT / "releases.json").read_text())
STATUSES = ("NO_RUNNABLE_REPRO", "NEEDS_SECRET", "NEEDS_SERVICE")
FEEDBACK_ROUNDS = 2


class CheckScript(BaseModel):
    issue: int
    status: Literal["READY", "NO_RUNNABLE_REPRO", "NEEDS_SECRET", "NEEDS_SERVICE", "CANNOT_REPRODUCE",
                    "FIX_NOT_IN_WHEEL"]
    reason: str
    code: Optional[str] = None
    attempts: list[dict] = []
    replies: list[str] = []
    usage: dict = {}


INSTRUCTIONS = """You turn an OpenMinion GitHub bug report into a standalone Python check script, and you test it.

Contract for the script:
- exit code 1 when the reported bug is present (print "BUG: <what you saw>")
- exit code 0 when the fixed behaviour is observed (print "FIXED: <what you saw>")
- no network, no API keys, no model provider; only the openminion package and the Python stdlib
- it runs in an empty temporary directory, with OPENMINION_HOME pointing there
- short; reuse the reporter's own repro code when they gave one
- end it with exactly this shape:

import sys
# ... setup taken from the reporter's repro ...
bug_present = <True when the Actual behaviour from the issue is observed>
if bug_present:
    print("BUG: <what you saw>")
    sys.exit(1)
print("FIXED: <what you saw>")
sys.exit(0)

The message lists the merged fix PR(s) for this issue (title, changed files). Call read_fix if you need
the maintainer's last comment. Test the behaviour that fix ACCEPTED, which can differ from the fix the reporter
proposed: a check for a fix that was never accepted is wrong.

You MUST call the try_check tool with your script and the reported version. On that version the bug
is present, so a correct script exits 1. If it exits 0 or crashes, fix the script and call try_check
again (at most 3 calls).

Last line of your reply: DONE when a try_check run exited 1, or one of
REFUSE NO_RUNNABLE_REPRO: <why> / REFUSE NEEDS_SECRET: <why> / REFUSE NEEDS_SERVICE: <why>
when the bug cannot be checked offline. Never invent behaviour the issue does not describe."""


# One-shot examples of the contract, each about a different issue than the ones extracted here.
EXAMPLES = {
    "positional": '''Example check (issue: @tool crashes with TypeError for positional-only parameters):
import sys
from openminion import tool

@tool
def add(a: int, b: int, /) -> int:
    return a + b

try:
    add.tool_decl.handler({"a": 2, "b": 3})
    bug_present, seen = False, "add(2, 3) ran"
except TypeError as e:
    bug_present, seen = True, f"TypeError: {e}"
if bug_present:
    print(f"BUG: {seen}")
    sys.exit(1)
print(f"FIXED: {seen}")
sys.exit(0)''',
    "annotations": '''Example check (issue: @tool fails when the module uses `from __future__ import annotations`):
from __future__ import annotations
import sys
from openminion import tool

@tool
def greet(name: str) -> str:
    return "hi " + name

try:
    greet.tool_decl.handler({"name": "x"})
    bug_present, seen = False, "greet ran"
except Exception as e:
    bug_present, seen = True, f"{type(e).__name__}: {e}"
if bug_present:
    print(f"BUG: {seen}")
    sys.exit(1)
print(f"FIXED: {seen}")
sys.exit(0)''',
}


def instructions_for(n: int) -> str:
    return INSTRUCTIONS + "\n\n" + EXAMPLES["annotations" if n == 474 else "positional"]  # never the issue being extracted


def fix_facts(fix: dict | None, limit: int = 5) -> str:
    """One line per merged fix PR: number, title and the shipped files it changes."""
    prs = (fix or {}).get("prs") or []
    lines = [f'#{p["number"]} "{p["title"]}" ({", ".join([f for f in p.get("files") or [] if f.startswith("src/")][:4]) or "no src files"})'
             for p in prs[-limit:]]
    return "Merged fix PR(s):\n" + "\n".join(lines) if lines else "No merged fix PR is recorded."


HOME = str(Path.home())


def scrub(s: str) -> str:
    """Drop the local home path (it carries the user name) from logged output."""
    return (s or "").replace(HOME, "~").replace(HOME.replace("\\", "/"), "~")


def control_version(version: str) -> str:
    """Where a READY check is run once more: the newest release, or dev when that is the reported one."""
    latest = max(RELEASES, key=vkey)
    return "dev" if version == latest else latest


def reported_version(created_at: str) -> str:
    """Latest PyPI release uploaded before the issue was opened."""
    return max((v for v, t in RELEASES.items() if t < created_at[:19]), key=vkey)


def normalise(code: str) -> str:
    """The exact script that runs. Approval shows and hashes this same string."""
    if "\n" not in code and "\\n" in code:
        # shortcut: small models sometimes send the script JSON-escaped twice; undo that one case only.
        # backslashreplace keeps non-latin-1 text intact through unicode_escape.
        code = code.encode("latin-1", "backslashreplace").decode("unicode_escape")
    return code


def known_version(version: str) -> bool:
    return version == "dev" or version in RELEASES


def digest(code: str, version: str) -> str:
    return hashlib.sha256(f"{version}\n{code}".encode()).hexdigest()


def _approved() -> dict[str, dict]:
    data = json.loads(APPROVED.read_text()) if APPROVED.exists() else {}
    return data if isinstance(data, dict) else {}  # old list format hashed code only, without the version: drop it


def make_approval(auto: bool):
    def approve(tool_name: str, args: dict, approval_id: str) -> bool:
        code, version = normalise(str(args.get("code", ""))), str(args.get("version", ""))
        if not known_version(version):
            print(f"denied {tool_name}: unknown version {version!r}")
            return False
        d = digest(code, version)
        seen = _approved().get(d)
        if seen and (auto or seen.get("by") == "human"):  # an auto approval never stands in for a human one
            return True
        if not auto:
            print(f"\n--- {tool_name} wants to run this script on openminion=={version} ---\n{code}\n---")
            if input("allow once? [y/N] ").strip().lower() != "y":
                return False
        APPROVED.parent.mkdir(exist_ok=True)
        APPROVED.write_text(json.dumps({**_approved(), d: {"by": "auto" if auto else "human"}}, indent=0))
        return True
    return approve


def make_try_check(log: list[dict]):
    @tool(dangerous=True, description="Run a check script once on an exact openminion version "
                                      "(for example '0.1.18'). Returns exit_code, stdout and stderr.")
    def try_check(code: str, version: str) -> dict:
        if not known_version(version):
            return {"error": f"unknown version {version!r}; use one of the released versions, e.g. the reported one"}
        code = normalise(code)
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(code)
        try:
            r = runner.run_once(Path(f.name), version, timeout=90)
        finally:
            Path(f.name).unlink(missing_ok=True)
        log.append({"by": "agent", "version": version, "rc": r.rc, "code": code, "stdout": r.stdout_tail,
                    "stderr": runner.tail(r.stderr_tail, 300)})  # full stdout tail: a long BUG line must stay whole
        return {"exit_code": r.rc, "stdout": runner.tail(r.stdout_tail, 800), "stderr": runner.tail(r.stderr_tail, 800)}
    return try_check


def make_read_fix(fix: dict | None, calls: list):
    @tool(min_scope="READ_ONLY", idempotent=True,
          description="Return the merged fix PR(s) for the issue being checked (number, title, merged date, "
                      "changed files) and the maintainer's last comment on the issue.")
    def read_fix(issue: int = 0) -> dict:
        calls.append(issue)  # the issue being extracted is answered whatever number the model passes
        return fix or {"prs": [], "maintainer_comment": None, "note": "no fix data; run `fixwatch fetch`"}
    return read_fix


WHEEL = ("src/openminion/", "pyproject.toml", "setup.py", "setup.cfg", "MANIFEST.in")  # packaging files change the wheel too


def fix_not_in_wheel(fix: dict | None) -> str | None:
    """Reason when every merged fix PR changes only files the wheel does not ship (docs, examples, tests), else None."""
    prs = (fix or {}).get("prs") or []
    if prs and all(p.get("files") and not any(f.startswith(WHEEL) for f in p["files"]) for p in prs):
        files = sorted({f.split("/")[0] if "/" in f else f for p in prs for f in p["files"]})
        return (f"fix PR(s) {', '.join('#' + str(p['number']) for p in prs)} change only {', '.join(files)}; "
                "the wheel ships src/openminion/ only, so no installed version can show the fix")
    return None


USAGE_KEYS = ("input_tokens", "output_tokens", "llm_calls", "tool_calls", "tool_errors", "duration_ms")


def add_usage(total: dict, stats: dict | None) -> dict:
    for k in USAGE_KEYS:
        total[k] = total.get(k, 0) + int((stats or {}).get(k) or 0)
    total["turns"] = total.get("turns", 0) + 1
    return total


def _bug_print(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print" and node.args):
        return False
    a = node.args[0]
    first = a.values[0] if isinstance(a, ast.JoinedStr) and a.values else a
    return isinstance(first, ast.Constant) and str(first.value).startswith("BUG")


def unconditional_bug(code: str) -> bool:
    """True when the script prints BUG but no BUG print sits under an `if` that tests something
    (a literal, or a name only ever bound to one literal like `bug_present = True`, tests nothing)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    binds: dict[str, list] = {}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                if isinstance(t, ast.Name):
                    binds.setdefault(t.id, []).append(n.value)
    literal = lambda t: isinstance(t, ast.Constant) or (
        isinstance(t, ast.Name) and t.id in binds and all(isinstance(v, ast.Constant) for v in binds[t.id])
        and len({repr(v.value) for v in binds[t.id]}) == 1)  # False then True in an except does test something
    if not any(_bug_print(n) for n in ast.walk(tree)):
        return False
    return not any(_bug_print(n) for i in ast.walk(tree) if isinstance(i, ast.If) and not literal(i.test)
                   for b in i.body + i.orelse for n in ast.walk(b))


def decide(number: int, version: str, log: list[dict], reply: str, replies: list[str] = ()) -> CheckScript:
    """Status comes from recorded tool runs, not from what the model says."""
    proven = [c for c in log if c["version"] == version and c["rc"] == 1 and runner.has_marker(c["stdout"], "BUG")]
    trail = [{k: c.get(k) for k in ("by", "version", "rc")} | {"stdout": scrub(runner.tail(c.get("stdout") or "", 300)),
                                                                "stderr": scrub(runner.tail(c.get("stderr") or "", 300))}
             for c in log]
    kw = {"attempts": trail, "replies": [r[-400:] for r in replies]}
    if proven:
        code = proven[-1]["code"]
        ctl = [c for c in log if c.get("by") == "control" and c["code"] == code]
        # M9: a BUG print under no real `if` is accepted only if a control run on a newer version did not print BUG.
        if unconditional_bug(code) and not (ctl and ctl[-1]["rc"] == 0 and runner.has_marker(ctl[-1]["stdout"], "FIXED")):
            return CheckScript(issue=number, status="CANNOT_REPRODUCE", **kw,
                               reason=f"check prints BUG without testing anything (control: {ctl[-1]['rc'] if ctl else 'not run'})")
        return CheckScript(issue=number, status="READY", reason=f"exit 1 on {version}", code=code, **kw)
    m = re.search(r"REFUSE (" + "|".join(STATUSES) + r"):\s*(.*)", reply)
    if m:
        return CheckScript(issue=number, status=m.group(1), reason=m.group(2).strip()[:300], **kw)
    if log:
        return CheckScript(issue=number, status="CANNOT_REPRODUCE",
                           reason=f"{len(log)} try_check runs, none exited 1 with a BUG: line on {version}", **kw)
    return CheckScript(issue=number, status="NO_RUNNABLE_REPRO",
                       reason=f"agent never ran a check; reply: {reply[-200:]!r}", **kw)


DROP = re.compile(r"cause|fix|patch|proposal|workaround|root|notes?$|related", re.I)


def trim_body(body: str, limit: int = 4000) -> str:
    """Keep what a check needs (summary, repro, expected, actual); drop fix proposals,
    which pull a small model into writing a patch instead of a test."""
    parts = re.split(r"(?m)^(#{1,4} .*)$", body)
    out = [parts[0]]
    for head, text in zip(parts[1::2], parts[2::2]):
        if not DROP.search(head.lstrip("# ")):
            out.append(head + text)
    return "".join(out).strip()[:limit]


CODE_BLOCK = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


def run_reply_code(reply: str, version: str, log: list[dict], approve, try_check) -> None:
    """The model sometimes writes the fixed script into its reply instead of calling try_check.
    Run the last such script through the same approval gate and recorded tool path, marked by=fixwatch."""
    blocks = [b for b in CODE_BLOCK.findall(reply) if "sys.exit" in b]
    if not blocks or any(c["code"] == blocks[-1] for c in log):
        return
    code = blocks[-1]
    if approve("try_check", {"code": code, "version": version}, "fixwatch-reply"):
        n = len(log)
        try_check(code=code, version=version)
        if len(log) > n:
            log[n]["by"] = "fixwatch"


def run_control(version: str, log: list[dict], approve, try_check) -> None:
    """Run the proven script once on control_version(version), recorded as by=control (M9 guard in decide)."""
    proven = [c for c in log if c["version"] == version and c["rc"] == 1 and runner.has_marker(c["stdout"], "BUG")]
    ctl = control_version(version)
    if proven and unconditional_bug(proven[-1]["code"]) and approve(  # decide reads the control only then
            "try_check", {"code": proven[-1]["code"], "version": ctl}, "fixwatch-control"):
        n = len(log)
        try_check(code=proven[-1]["code"], version=ctl)
        if len(log) > n:
            log[n]["by"] = "control"


def feedback(last: dict, version: str) -> str:
    if last["rc"] == 1 and runner.has_marker(last["stdout"], "BUG") and unconditional_bug(last["code"]):
        return ("Your check prints BUG without testing anything. bug_present must be computed from the "
                "behaviour you observe, not set to a literal.")
    err = re.findall(r"(?m)^\w*(?:Error|Exception)\b.*$", last.get("stderr") or "")
    if not runner.has_marker(last["stdout"], "BUG") and err and re.match(r"ModuleNotFoundError|ImportError|AttributeError", err[-1]):
        # name the place only when the error names its module: a missing stdlib name (asyncio.coroutines.Coroutine)
        # is not an openminion problem, and `'Agent' object has no attribute` names no module at all
        m = re.search(r"(?:module|named|from) '([\w.]+)'", err[-1])
        top = m.group(1).split(".")[0] if m else ""
        where = (f": that name does not exist in openminion=={version}" if top == "openminion" else
                 ": that name does not exist in Python's standard library" if top in sys.stdlib_module_names else "")
        return (f"Your check crashed on {version} with `{err[-1].strip()}`{where}. "
                "Use only the imports and names that appear in the issue's repro code, and plain checks such as "
                "isinstance, `in` or == on the values you print.")
    if last["rc"] == 1 and not runner.has_marker(last["stdout"], "BUG"):
        return (f"Your check exited 1 on {version} but printed no 'BUG:' line, so it crashed or did not decide. "
                "End the script with the bug_present / BUG: / FIXED: block from your instructions.")
    if last["rc"] == 0:
        return (f"Your check exited 0 (FIXED) on {version}, but the bug is present on {version}. "
                "Compare its output with the issue's Actual section: bug_present tests the wrong thing.")
    return f"Your check crashed with exit code {last['rc']} on {version}."


def extract(issue: dict, auto_approve: bool = False, agent_id: str | None = None,
            fix: dict | None = None) -> CheckScript:
    version = reported_version(issue["createdAt"])
    usage = {k: 0 for k in USAGE_KEYS} | {"turns": 0, "read_fix_calls": 0}
    why = fix_not_in_wheel(fix)
    if why:  # decided from the fix PRs alone: no model call
        return CheckScript(issue=issue["number"], status="FIX_NOT_IN_WHEEL", reason=why, usage=usage)
    log: list[dict] = []
    reads: list = []
    message = (f"Issue #{issue['number']}: {issue['title']}\nReported version: {version}\n\n"
               f"{trim_body(issue['body'])}\n\n{fix_facts(fix)}\n\nDo not propose a fix. Write the check script and call "
               f"try_check(code=<script>, version='{version}').")
    approve = make_approval(auto_approve)
    reply = ""
    replies: list[str] = []
    TRACES.mkdir(parents=True, exist_ok=True)
    trace = (TRACES / f"{issue['number']}.jsonl").open("w", encoding="utf-8")
    turn = [0]

    def on_delta(ev: object) -> None:  # payload shape is not documented: log it generically, trimmed
        d = ev if isinstance(ev, dict) else getattr(ev, "model_dump", lambda: {"repr": repr(ev)})()
        trace.write(json.dumps({"turn": turn[0]} | {str(k): scrub(str(v))[:200] for k, v in d.items() if v not in (None, "", [], {})}) + "\n")

    try:
        try_check = make_try_check(log)
        with Agent(instructions=instructions_for(issue["number"]), tools=[make_read_fix(fix, reads), try_check], agent_id=agent_id,
                   session_id=f"fixwatch-extract-{issue['number']}") as agent:
            result = agent.run_stream(message, on_delta=on_delta, approval_callback=approve, timeout_seconds=1200)
            add_usage(usage, result.stats)
            reply = result.text
            replies.append(reply)
            run_reply_code(reply, version, log, approve, try_check)
            for _ in range(FEEDBACK_ROUNDS):
                if not log or decide(issue["number"], version, log, reply).status == "READY" or "REFUSE" in reply:
                    break
                last = log[-1]
                turn[0] += 1
                # A fresh turn, not thread_id=: continuing the thread returns the canned
                # "could not safely update the task conditions" reply on 0.1.27 (see BUILDING_BLOCKS_TESTED.md).
                result = agent.run_stream(
                    message + "\n\nYour previous check was:\n```python\n" + last["code"] + "\n```\n"
                    + feedback(last, version) + f"\nstdout:\n{runner.tail(last['stdout'], 300)}\nstderr:\n{last['stderr']}\n"
                    f"Fix the check and call try_check again with version='{version}'.",
                    on_delta=on_delta, approval_callback=approve, timeout_seconds=1200)
                add_usage(usage, result.stats)
                reply = result.text
                replies.append(reply)
                run_reply_code(reply, version, log, approve, try_check)
            run_control(version, log, approve, try_check)
    except ProviderError as e:
        reply = f"provider error: {e.code}"
    except Exception as e:  # e.g. a uv install failure inside try_check: keep the runs already recorded
        reply = f"error: {type(e).__name__}: {e}"
    finally:
        trace.close()
        if not Path(trace.name).stat().st_size:  # nothing streamed: leave no empty file
            Path(trace.name).unlink()
    usage["read_fix_calls"] = len(reads)
    return decide(issue["number"], version, log, reply, replies).model_copy(update={"usage": usage})
