"""Rules that explain the obvious failures without a model. Whatever they cannot place goes to the agent."""
from __future__ import annotations

import ast
import re

from .extract import Item

PLACEHOLDER = re.compile(
    r"<[A-Za-z][A-Za-z0-9_.-]*>"                     # <session-id>
    r"|/path/to\b|/absolute/path\b"                  # /path/to/...
    r"|\b(?:TASK|TASK_ID|AGENT|RUN_ID|SESSION_ID|RETURNED_ID|RETURNED_VERSION|SCHEDULER_\w+|FULL_VERSION_HASH|[A-Z]+_AGENT)\b"
)
RULES: list[tuple[str, re.Pattern, str]] = [
    ("needs_terminal", re.compile(r"requires a TTY|needs an interactive terminal|Setup cancelled|not a terminal|isatty", re.I),
     "Needs an interactive terminal; the sandbox has none."),
    ("needs_service", re.compile(r"Missing credential|Export [A-Z_]+_API_KEY|support is not installed\. Install OpenMinion with the|"
                                 r"Name or service not known|Connection refused|docker: command not found", re.I),
     "Needs a credential, an optional extra or a network service the sandbox does not have."),
]


USAGE_ONLY = re.compile(r"\s*usage: ", re.I)
ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07|[@-Z\\-_])|\r")
TTY_SECONDS = 20


BARE_LAUNCH = re.compile(r"""^openminion(?:\s+-[\w-]+(?:[ =](?:"[^"]*"|'[^']*'|[^\s-]\S*))?)*\s*$""")


def needs_tty_check(item: Item, run: dict) -> bool:
    """A shell command that failed by printing only its usage text, or a bare interactive launch (`openminion` with
    flags only), may just be missing a terminal (finding 6). Either way a pseudo-terminal run is evidence."""
    if item.kind != "shell" or run.get("ok") or run.get("timed_out"):
        return False
    return bool(USAGE_ONLY.match(run.get("output", "")) or BARE_LAUNCH.match(" ".join(item.code.split())))


def tty_check(sb, item: Item) -> dict:
    """Run it again in a pseudo-terminal: if it then waits for input or succeeds, it is interactive by design."""
    r = sb.run_tty(item.code, item.preamble, timeout=TTY_SECONDS).to_dict()
    r["output"] = ANSI.sub("", r.get("output", ""))[-1500:]
    return r


def triage(item: Item, run: dict) -> dict | None:
    """Return a verdict for failures with an unambiguous cause, else None."""
    out = run.get("output", "")
    tty = run.get("tty_run")
    if tty and not (tty.get("timed_out") or tty.get("exit_code") == 0):
        out = tty.get("output", "")  # it failed in a terminal too: that output is what a reader sees, so the rules read it
    if tty and (tty.get("timed_out") or tty.get("exit_code") == 0):
        how = f"kept running for {TTY_SECONDS} s, waiting for input" if tty.get("timed_out") else "ran and exited 0"
        first = next((ln.strip() for ln in tty.get("output", "").splitlines() if ln.strip()), "")
        return {"category": "needs_terminal", "by": "rule:tty",
                "explanation": (f"Without a terminal it printed its usage text and exited {run.get('exit_code')}. "
                                if USAGE_ONLY.match(run.get("output", "")) else f"Without a terminal it exited {run.get('exit_code')}. ")
                               + f"Run again in a pseudo-terminal it {how}, so it is interactive by design.",
                "evidence": first[:240] or f"pseudo-terminal run: {how}"}
    if run.get("timed_out") and re.search(r"Serving .* at http|Listening on|Uvicorn running|Press Ctrl", out):
        return {"category": "needs_terminal", "explanation": "Starts a long-running server; it was still serving when stopped.",
                "evidence": _line(out, r"Serving|Listening|running|Ctrl"), "by": "rule:server"}
    for cat, pat, why in RULES:
        if pat.search(out):
            return {"category": cat, "explanation": why, "evidence": _line(out, pat.pattern), "by": f"rule:{cat}"}
    name = _undefined_name(item, out)
    if name:
        return {"category": "fragment", "by": "rule:fragment",
                "explanation": f"A partial snippet: it uses {name!r} without creating it, so it shows a pattern rather than a runnable example.",
                "evidence": _line(out, r"NameError")}
    own = _own_file(item, out)
    if own:
        return {"category": "placeholder", "by": "rule:own_file",
                "explanation": f"It points at {own}, a file of the reader's own that the docs do not provide, and fails because it is not there.",
                "evidence": _line(out, re.escape(own.split("/", 1)[1].rstrip("/")))}
    m = PLACEHOLDER.search(item.code)
    if m:
        return {"category": "placeholder", "explanation": f"Contains the placeholder {m.group(0)!r}, which the reader replaces.",
                "evidence": m.group(0), "by": "rule:placeholder"}
    return None


def _own_file(item: Item, out: str) -> str | None:
    """A one-segment ./path in a shell example that the error reports missing: the reader's own file, not the docs'."""
    if item.kind != "shell":
        return None
    for tok in re.findall(r"(?<![\w/.])\.\.?/[\w.-]+/?(?=\s|$|[\"'])", item.code):
        name = re.escape(tok.split("/", 1)[1].rstrip("/"))
        if re.search(rf"(No such file|not found|does not exist|Expected one)[^\n]*{name}|{name}[^\n]*(not found|does not exist)", out):
            return tok
    return None


def _bound_names(code: str) -> set[str] | None:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def _undefined_name(item: Item, out: str) -> str | None:
    """A Python block that fails with NameError on a name it never binds is a fragment, not a broken example."""
    if item.kind != "python":
        return None
    m = re.search(r"NameError: name '(\w+)' is not defined", out)
    bound = _bound_names(item.code) if m else None
    return m.group(1) if m and bound is not None and m.group(1) not in bound else None


def _line(text: str, pattern: str) -> str:
    for line in text.splitlines():
        if re.search(pattern, line, re.I):
            return line.strip()[:240]
    return ""
