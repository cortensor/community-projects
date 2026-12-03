"""The investigator: an OpenMinion agent that explains one failing docs item and drafts a fix.

The agent gets read-only tools (docs, CLI help, installed source) and one write tool that
runs a candidate fix inside the page's sandbox. That write tool goes through OpenMinion's
action policy, so every run asks for approval; the approval callback here approves only
runs that target the sandbox and records each decision. docsrun itself then re-runs the
proposed fix in a fresh sandbox step before calling it verified: the agent's own claim is
never trusted.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .extract import Item
from .sandbox import PageSandbox, RunResult

Category = Literal[
    "doc_bug",            # the docs are wrong for this release: command, flag, API, path or output
    "runtime_bug",        # the docs are right but OpenMinion itself crashes or misbehaves
    "placeholder",        # written with values the reader must fill in
    "needs_service",      # needs a credential, network service, binary or hardware the sandbox lacks
    "needs_terminal",     # interactive or long-running by design (TTY, server, watcher)
    "depends_on_earlier", # fails only because an earlier step on the page did not happen
    "fragment",           # a partial snippet that uses names defined elsewhere; not meant to run alone
    "model_output",       # code and docs are fine; the model's answer did not fit (e.g. not JSON)
    "unclear",
]


class Verdict(BaseModel):
    category: Category
    explanation: str = Field(description="One or two sentences a docs maintainer can act on.")
    evidence: str = Field(default="", description="The exact error line or help text that proves it.")
    fixed_code: str = Field(default="", description="Corrected snippet or command for doc_bug, else empty.")


# 0.1.25 keeps only ~160 tokens of Agent(instructions=...) (context identity budget) and marks the cut only
# inside the prompt, so the instructions stay short and the rules and case facts come from get_case().
INSTRUCTIONS = """You diagnose one failing example from the OpenMinion 0.1.25 docs. Call get_case first: it has the
example, how it failed and the rules. Then use at most 4 more tool calls. Answer with JSON only:
{"category": ..., "explanation": ..., "evidence": ..., "fixed_code": ...}"""

RULES = """It failed when run exactly as written in a clean sandbox (fresh HOME, openminion==0.1.25 installed, a
working model provider configured unless the page sets one up itself, the docs tree as the working directory).
Find out why with the tools; do not guess. When an error says a file or setting is missing, compare where the
command looks with the files the page created.

Decide one category:
- doc_bug: the docs are wrong for 0.1.25 (unknown command or flag, wrong API, wrong path, wrong output).
- runtime_bug: the docs look right but OpenMinion itself crashes or misbehaves.
- placeholder: the example contains values the reader must replace (<id>, YOUR_KEY, ...).
- needs_service: needs a credential, network service, binary or hardware the sandbox does not have.
- needs_terminal: interactive or long-running by design (needs a TTY, runs a server or watcher).
- depends_on_earlier: fails only because an earlier step on the same page did not happen (it failed in the sandbox,
  or it is a manual step). If the earlier steps ran and the example asks for something they never create (another
  name, id or path), that is a doc_bug.
- fragment: a partial snippet that uses names or files defined elsewhere; it shows a pattern, it is not meant to run alone.
- model_output: code and docs are fine; the configured model's answer did not fit what the example expects.
- unclear: you could not tell.

Before you choose doc_bug or runtime_bug, ask: would a reader following this page in an interactive terminal, with
their own provider set up and any service the page mentions running, hit the same failure? If not, the cause is the
sandbox, so pick needs_terminal, needs_service, depends_on_earlier, fragment or placeholder. If the docs themselves
say a command needs a terminal, a daemon or an extra, it is not a doc_bug. When the case has a pseudo-terminal run,
that is what a reader's terminal shows: if it fails there too, the missing terminal is not the cause.

For doc_bug, put the smallest corrected example in fixed_code: runnable code or a command, never prose. It must
contain the example's own command or code, corrected, not only the steps before it: docsrun runs fixed_code on its
own and counts the fix only if it runs the example. Check it with run_candidate before you answer. Leave fixed_code
empty for every other category.
explanation: two sentences a docs maintainer can act on. evidence: the decisive error or help line, quoted.
"""


ASK = "Diagnose the failing docs example from get_case and reply with the verdict JSON."
ASK_AGAIN = "A first look said doc_bug, but its fix did not pass. Call get_case for the case and the fix result, then reply with the verdict JSON."


def keep_fix_for_doc_bug(v: dict | None) -> dict | None:
    """fixed_code belongs to doc_bug verdicts only (the rules say so); any other fix is set aside, not counted."""
    if v and v.get("fixed_code") and v.get("category") != "doc_bug":
        return {**v, "fixed_code": "", "set_aside_fix": v["fixed_code"]}
    return v


def fix_proven(fc: dict | None) -> bool:
    return bool(fc and fc.get("ok") and fc.get("runs_example"))


def _clip(text: str, n: int = 3000) -> str:
    return text if len(text) <= n else text[: n // 3] + "\n...\n" + text[-(2 * n) // 3 :]


class Investigation:
    """Tools for one failing item, bound to that item's page sandbox."""

    def __init__(self, sb: PageSandbox, item: Item, site_packages: Path, case_text: str = "", on_event=None):
        self.sb, self.item, self.site = sb, item, site_packages
        self.case_text = case_text
        self.on_event = on_event  # live view: called with each trace entry as it happens
        self.log: list[dict] = []  # every tool call and approval, for the UI and the record
        self.calls = 0

    MAX_CALLS = 6

    def _spend(self) -> str | None:
        """Hard tool budget: the model is told the limit, this enforces it."""
        self.calls += 1
        if self.calls > self.MAX_CALLS:
            self._note("budget", calls=self.calls)
            return "Tool budget used up. Do not call more tools: reply now with the JSON verdict."
        return None

    def _note(self, event: str, **kw) -> None:
        rec = {"t": round(time.time(), 2), "event": event, **kw}
        self.log.append(rec)
        if self.on_event:
            try:
                self.on_event(rec)
            except Exception:  # noqa: BLE001
                pass

    def tools(self):
        from openminion import tool

        sb, item, site = self.sb, self.item, self.site

        @tool(min_scope="READ_ONLY", idempotent=True)
        def get_case() -> str:
            """The failing example, its output when run as written, and the rules for the verdict."""
            self._note("get_case")
            return self.case_text

        @tool(min_scope="READ_ONLY", idempotent=True)
        def read_docs(path: str, start_line: int = 1, end_line: int = 80) -> str:
            """Read lines of a file in the docs tree (relative path, e.g. README.md or docs/getting-started.md)."""
            if stop := self._spend():
                return stop
            p = (sb.work / path).resolve()
            if not str(p).startswith(str(sb.work.resolve())) or not p.is_file():
                return f"no such file: {path}"
            lines = p.read_text(errors="replace").splitlines()
            s, e = max(1, start_line), min(len(lines), max(start_line, end_line), start_line + 40)
            self._note("read_docs", path=path, lines=f"{s}-{e}")
            return "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))

        @tool(min_scope="READ_ONLY", idempotent=True)
        def cli_help(subcommand: str = "") -> str:
            """Show `openminion <subcommand> --help` from the installed 0.1.25 CLI. Use '' for the top level."""
            if stop := self._spend():
                return stop
            parts = [p for p in subcommand.split() if re.fullmatch(r"[a-z0-9_-]+", p)]
            r = sb.run_shell("openminion " + " ".join(parts + ["--help"]), timeout=30)
            self._note("cli_help", subcommand=" ".join(parts), exit_code=r.exit_code)
            return _clip(r.output, 1500)

        @tool(min_scope="READ_ONLY", idempotent=True)
        def search_source(pattern: str) -> str:
            """Search the installed openminion 0.1.25 package source with a regular expression (max 15 hits)."""
            if stop := self._spend():
                return stop
            r = subprocess.run(["grep", "-rnE", "--include=*.py", "-m", "3", pattern, "openminion"],
                               cwd=site, capture_output=True, text=True, timeout=30)
            hits = r.stdout.splitlines()[:15]
            self._note("search_source", pattern=pattern, hits=len(hits))
            return "\n".join(h[:240] for h in hits) or "no matches"

        @tool(description="Run a candidate fix in the sandbox. kind is 'shell' or 'python'. Returns exit code and output.")
        def run_candidate(code: str, kind: str = "shell") -> str:
            if stop := self._spend():
                return stop
            r = sb.run_python(code, timeout=90, preamble=item.preamble) if kind == "python" else sb.run_shell(code, preamble=item.preamble, timeout=60)
            self._note("run_candidate", lang=kind, code=code[:400], exit_code=r.exit_code, timed_out=r.timed_out)
            return f"exit_code={r.exit_code} timed_out={r.timed_out}\n{_clip(r.output, 1500)}"

        return [get_case, read_docs, cli_help, search_source, run_candidate]

    def approve(self, tool_name: str, args: dict, approval_id: str) -> bool:
        ok = tool_name.endswith("run_candidate")
        self._note("approval", tool=tool_name, approved=ok, approval_id=approval_id)
        return ok


def cli_help_for(sb: PageSandbox, cmd: str) -> str:
    """--help of the deepest subcommand path of an openminion command line that the CLI accepts."""
    words = cmd.split()
    if not words or words[0] != "openminion":
        return ""
    path = [w for w in words[1:4] if re.fullmatch(r"[a-z][a-z0-9_-]*", w)]
    for n in range(len(path), -1, -1):
        r = sb.run_shell("openminion " + " ".join(path[:n] + ["--help"]), timeout=30)
        if r.exit_code == 0:
            return f"$ openminion {' '.join(path[:n] + ['--help'])}\n" + _clip(r.output, 1800)
    return ""


def _calls(code: str) -> set[str]:
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            out.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    return out - {"", "print"}


def runs_example(kind: str, code: str, fixed: str) -> bool:
    """A fix counts only if it runs the example itself, not just the setup before it: a shell fix must contain the
    example's command words (up to the first option), a Python fix at least half of the example's calls."""
    if kind == "python":
        want = _calls(code)
        return bool(fixed.strip()) and (not want or len(want & _calls(fixed)) * 2 >= len(want))
    words = []
    for w in re.sub(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)+", "", code.strip()).split():
        if w.startswith("-") or any(c in w for c in "<\"'$|>&;"):
            break
        words.append(w)
        if len(words) == 3:
            break
    return bool(words) and re.search(r"\s+".join(map(re.escape, words)), fixed) is not None


def last_error_line(output: str) -> str:
    """The last line that reads like an error: in a traceback the final line names the cause."""
    hits = [ln.strip() for ln in output.splitlines()
            if re.search(r"(Error|Exception|error:|failed|not found|No such file|Traceback)", ln) and " INFO " not in ln]
    return hits[-1][:400] if hits else ""


def item_prompt(item: Item, run: dict, help_text: str = "", history: list[tuple[Item, dict]] | None = None,
                changed: list[str] | None = None, setup_log: list[dict] | None = None) -> str:
    what = {"python": "Python block", "shell": "shell command", "example": "example script"}[item.kind]
    result = "timed out (still running) after" if run.get("timed_out") else f"exited with code {run.get('exit_code')} after"
    lines = [
        f"A {what} from {item.page} line {item.line} (section \"{item.heading}\").",
        "",
        f"Text just before it in the docs: {item.context[-500:]}",
        "",
        "The example:",
        item.code,
        "",
    ]
    if history:
        lines += ["Earlier examples on the same page, already run in this same sandbox, in order:"]
        lines += [f"- line {h.line}: {h.code.strip().splitlines()[0][:100] if h.code.strip() else ''} -> "
                  f"{'ok' if r.get('ok') else 'exit ' + str(r.get('exit_code'))}" for h, r in history[-12:]]
        lines += [""]
    if changed is not None:
        lines += ["Files the earlier examples on this page created or changed (~ = HOME, . = docs tree, the working directory): "
                  + ("; ".join(changed) if changed else "none"), ""]
    if item.preamble:
        lines += ["Setup lines from earlier on the page (variables, export, cd, file copies), already run once in this sandbox: "
                  + "; ".join(item.preamble), ""]
        failed = [s for s in (setup_log or []) if s.get("exit_code") != 0]
        if failed:
            lines += ["Setup lines that failed: " + "; ".join(f"{s['line']} -> exit {s['exit_code']}: {s['output'][-200:]}" for s in failed), ""]
    lines += [f"Run exactly as written, it {result} {run.get('seconds')} s. Last output:", _clip(run.get("output", ""), 2000)]
    if tty := run.get("tty_run"):
        state = "was still running (waiting for input) when stopped" if tty.get("timed_out") else f"exited with code {tty.get('exit_code')}"
        lines += ["", f"Run again in a pseudo-terminal with empty input (as a reader's terminal), it {state}. Last output there:", _clip(tty.get("output", ""), 800)]
    if err := last_error_line(run.get("output", "")):
        lines += ["", "Last error line in the output: " + err]
    if help_text:
        lines += ["", "Help text of the installed CLI for this command:", help_text]
    return "\n".join(lines)


ALIASES = {"explanation": ("explanation", "reason", "cause", "verdict", "summary", "why"),
           "evidence": ("evidence", "error", "proof"),
           "fixed_code": ("fixed_code", "fix", "fixed", "corrected", "corrected_code")}


CATEGORIES = Category.__args__


def _category(value) -> str | None:
    """Map near-misses such as "example/model-output mismatch" or "Doc bug" onto a known category."""
    if not isinstance(value, str):
        return None
    norm = re.sub(r"[^a-z]+", "_", value.lower()).strip("_")
    if norm in CATEGORIES:
        return norm
    hits = [c for c in CATEGORIES if c in norm]
    return hits[0] if len(hits) == 1 else value


def parse_verdict(text: str) -> Verdict | None:
    """Accept the verdict JSON even when the final-answer pass renames a field or adds a prefix."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        raw = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    data = {"category": _category(raw.get("category"))}
    for key, names in ALIASES.items():
        data[key] = next((str(raw[n]) for n in names if isinstance(raw.get(n), (str, int, float)) and str(raw[n]).strip()), "")
    try:
        return Verdict.model_validate(data)
    except Exception:  # noqa: BLE001
        return None


def investigate(sb: PageSandbox, item: Item, run: dict, site_packages: Path, config_path: Path, timeout: float = 240,
                on_event=None, history: list[tuple[Item, dict]] | None = None) -> dict:
    from openminion import Agent, AgentOutputValidationError

    t = time.time()
    out: dict = {"id": item.id}
    # The case facts come from the get_case tool and the user turn stays one short line: 0.1.25's entry call
    # asks the model to quote the user's request verbatim in a task_update, and long multi-line requests
    # come back misquoted, which ends the turn with "I could not safely update the task conditions".
    help_text = cli_help_for(sb, item.code) if item.kind == "shell" else ""
    changed = sb.changed_files()
    setup_log = list(sb.setup_log)
    inv = Investigation(sb, item, site_packages, RULES + "\n## The failing example\n" + item_prompt(item, run, help_text, history, changed, setup_log), on_event)
    try:
        def session(sid: str):
            return Agent(instructions=INSTRUCTIONS, tools=inv.tools(), config_path=str(config_path), forced_tools=["get_case"],
                         output_type=Verdict, session_id=sid)

        def turn(agent, ask: str):
            res, v = None, None
            for attempt in range(2):
                try:
                    res = agent.run(ask, timeout_seconds=timeout, approval_callback=inv.approve)
                    v = res.output if isinstance(res.output, Verdict) else parse_verdict(res.text)
                except AgentOutputValidationError as exc:
                    v = parse_verdict(getattr(exc, "raw_text", "") or "")
                    inv._note("invalid_output", raw=(getattr(exc, "raw_text", "") or "")[:300])
                if v is not None:
                    break
                inv._note("retry", reason=(res.text if res else "")[:200])
                inv.calls = 0
            return res, keep_fix_for_doc_bug(v.model_dump() if v else None)

        with session(f"docsrun-{item.id}") as agent:
            res, v = turn(agent, ASK)
        fc = check_fix(sb, item, v["fixed_code"]) if v and v.get("fixed_code") else None
        if v and v.get("category") == "doc_bug" and not fix_proven(fc):
            # A docs-bug verdict stands on a fix that runs. A fresh session (a second turn in the same one runs out of
            # token budget on 0.1.25) gets the case plus the first verdict and what its fix did, and answers once more.
            why = ("it gave no fixed_code" if fc is None else
                   f"docsrun ran your fixed_code: exit {fc.get('exit_code')}" + (", timed out" if fc.get("timed_out") else "")
                   + ("" if fc.get("runs_example") else "; it does not contain the example's own command or calls, so it is not counted")
                   + ". Last output:\n" + _clip(fc.get("output", ""), 1200))
            inv.case_text += ("\n\n## A first look said doc_bug\n" + json.dumps({k: v[k] for k in ("category", "explanation", "fixed_code")})
                              + "\n\n## Fix check\n" + why
                              + "\n\nEither give fixed_code that runs the example and passes (check it with run_candidate), "
                              "or choose the category that fits what has now been seen.")
            inv._note("revise", reason=why[:300])
            inv.calls = 0
            out.update(first_verdict=v, first_fix_check=fc)
            with session(f"docsrun-{item.id}-revise") as agent:
                res2, v2 = turn(agent, ASK_AGAIN)
            if v2:
                res, v = res2, v2
                fc = check_fix(sb, item, v["fixed_code"]) if v.get("fixed_code") else None
        out.update(verdict=v, raw_text=(res.text if res else "")[-2000:],
                   stats=res.stats if res else None, run_id=res.run_id if res else None)
        if fc:
            out["fix_check"] = fc
    except Exception as exc:  # noqa: BLE001
        out.update(verdict=None, error=f"{type(exc).__name__}: {str(exc)[:400]}")
    out["seconds"] = round(time.time() - t, 1)
    out["help_text"] = help_text
    out["changed_files"] = changed
    out["setup_log"] = setup_log
    out["trace"] = inv.log
    return out


def check_fix(sb: PageSandbox, item: Item, fixed_code: str) -> dict:
    """Run a proposed fix in the page sandbox, on its own, after the page's setup lines."""
    r: RunResult = (sb.run_python(fixed_code, preamble=item.preamble) if item.kind == "python"
                    else sb.run_shell(fixed_code, preamble=item.preamble))
    return {**r.to_dict(), "runs_example": runs_example(item.kind, item.code, fixed_code)}
