"""repro-check: pre-flight a bug report before you file it.

Reads a draft bug report (Markdown or plain text), searches the target
repository's existing issues with a read-only tool, checks the draft against
the four things a maintainer needs (steps, expected, actual, evidence), and
prints one structured verdict.

One OpenMinion turn with two tools:
  1. the first tool call is forced to be `search_issues`; the model searches
     again if a search finds nothing;
  2. the model then calls `submit_verdict`; its arguments are validated with
     Pydantic by the application.

If the model ends the turn without a verdict, a second forced-tool turn asks
for it. On the models tested, plain turns and `output_type` turns were
answered by the runtime's clarify message instead of the model (see
FINDINGS.md).

The application checks that every issue number the model names came from this
run's search; a number the search tool never returned is dropped and reported.
Whether a listed issue is the same problem is for the reader to decide.
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from openminion import Agent, ProviderError, TurnTimeoutError, tool
from openminion.base.config.manager import ConfigManagerError

DEFAULT_REPO = "openminion/openminion"
MAX_SEARCHES = 4
PER_SEARCH = 5  # issues GitHub returns per request
MAX_LINES = 8  # issues one search_issues call returns to the model

# Filled by the tool; read by the application after the turns.
_state: dict = {
    "repo": DEFAULT_REPO, "calls": [], "seen": {}, "verdict": None, "verdict_error": None,
    "fallback": False,
}


def _github_search(terms: str) -> list[dict]:
    q = f"repo:{_state['repo']} is:issue {terms}"
    url = f"https://api.github.com/search/issues?per_page={PER_SEARCH}&q=" + urllib.parse.quote(q)
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "repro-check",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response).get("items", [])


@tool(min_scope="READ_ONLY", idempotent=True)
def search_issues(query: str) -> str:
    """Search the repository's issues (open and closed) for a few keywords.

    Use 2 to 5 plain keywords, no quotes and no operators. Returns issues
    one per line as `#number [state] title`: first the ones that contain all
    the keywords, then, under a separate heading, ones that contain any of
    them.
    """

    if len(_state["calls"]) >= MAX_SEARCHES:
        return "search budget used up; answer with what you have"
    words = re.sub(r"[^\w\s.-]", " ", query).split()[:6]
    words = [word for word in words if word.upper() not in ("OR", "AND", "NOT")]
    call = {"query": " ".join(words)}
    try:
        # GitHub requires every keyword to match, so a query can miss an
        # issue that uses one different word. When fewer than PER_SEARCH
        # issues match, the application adds issues that match any keyword
        # (GitHub's best-match order) and labels them.
        strict = _github_search(" ".join(words))
    except urllib.error.HTTPError as exc:
        _state["calls"].append({**call, "error": exc.code})
        return f"search failed with HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError) as exc:
        _state["calls"].append({**call, "error": str(exc)})
        return "search failed: network error"
    loose = []
    if len(strict) < PER_SEARCH and len(words) > 1:
        known = {int(item["number"]) for item in strict}
        try:
            loose = [
                item
                for item in _github_search(" OR ".join(words))
                if int(item["number"]) not in known
            ][: MAX_LINES - len(strict)]
        except (urllib.error.URLError, TimeoutError) as exc:
            # The all-keyword results are kept; the run records that the
            # wider search did not happen.
            call["any_keyword_error"] = getattr(exc, "code", None) or str(exc)

    def line(item: dict) -> str:
        number = int(item["number"])
        _state["seen"][number] = {
            "title": str(item["title"]),
            "state": item.get("state"),
            "url": item.get("html_url"),
        }
        return f"#{number} [{item.get('state')}] {item['title']}"

    lines = [line(item) for item in strict]
    if loose:
        call.update(all_keywords=len(strict), any_keyword=True)
        lines.append(
            "other issues that contain any of the keywords (they may be unrelated):"
            if strict
            else "no issue contains all the keywords; closest matches for any of them (they may be unrelated):"
        )
        lines += [line(item) for item in loose]
    _state["calls"].append({**call, "hits": len(strict) + len(loose)})
    return "\n".join(lines) if lines else "no matching issues"


def _completed_searches() -> list[dict]:
    """Searches that got an answer from GitHub; a failed request is not one."""

    return [call for call in _state["calls"] if "error" not in call]


class Duplicate(BaseModel):
    number: int = Field(description="Issue number exactly as the search returned it")
    why: str = Field(description="One sentence: what makes it the same problem")


CHECKS =("steps", "expected", "actual", "evidence", "version")
CORE_CHECKS = ("steps", "expected", "actual", "evidence")
MIN_QUOTE_CHARS = 8
MIN_SEARCHES_WITHOUT_HITS = 2


class Verdict(BaseModel):
    """What the model submits. A check passes only with a quote from the draft."""

    steps_passage: str = ""
    expected_passage: str = ""
    actual_passage: str = ""
    evidence_passage: str = ""
    version_passage: str = ""
    missing: list[str] = Field(description="Short phrases: what to add before filing")
    possible_duplicates: list[Duplicate]
    verdict: Literal["ready", "needs_work", "likely_duplicate"]
    next_step: str = Field(description="One sentence the reporter can act on")


def _normalize(text: str) -> str:
    # Models sometimes send a line break as the two characters backslash-n.
    text = re.sub(r"\\[nrt]", " ", text.lower())
    text = re.sub(r"[`*_#>\"'‘’“”]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _body_map(draft: str) -> tuple[str, list[bool]]:
    """Normalised draft, and for each character whether it is body text."""

    pieces, flags = [], []
    for line in draft.splitlines():
        text = _normalize(line)
        if not text:
            continue
        if pieces:
            pieces.append(" ")
            flags.append(False)
        pieces.append(text)
        flags.extend([not line.lstrip().startswith("#")] * len(text))
    return "".join(pieces), flags


def _find_body_passage(haystack: str, is_body: list[bool], part: str, start: int) -> tuple[int, int] | None:
    """(start, end) of the first occurrence of part at or after start that has
    enough body text, or None."""

    at = haystack.find(part, start)
    while at >= 0:
        end = at + len(part)
        if sum(is_body[at:end]) >= MIN_QUOTE_CHARS:
            return at, end
        at = haystack.find(part, at + 1)
    return None


def verify_quotes(verdict: Verdict, draft: str) -> tuple[dict[str, bool], list[str]]:
    """Check each quote against the draft.

    Returns (check name -> passed, names of checks whose quote was given but
    not accepted). A quote passes if every part of it (parts are separated by
    "..." or "…") occurs in the draft, the parts occur in the order given, and
    each part has at least MIN_QUOTE_CHARS characters of body text after
    normalisation. Text on a Markdown heading line ("## Expected") is not body
    text: a heading says a section exists, not that it has content. Case,
    whitespace and Markdown marks are ignored.

    One passage proves one item. Two passages count as different only if one
    of them has at least MIN_QUOTE_CHARS characters of the draft that the
    other does not cover; otherwise the later item is not accepted. A log
    line quoted for "evidence" may therefore lie inside a longer sentence
    quoted for "actual", but the same sentence cut two ways proves one item.
    """

    haystack, is_body = _body_map(draft)
    checks, unverified, accepted = {}, [], []
    for name in CHECKS:
        quote = getattr(verdict, f"{name}_passage").strip()
        parts = [_normalize(part) for part in re.split(r"\.\.\.|…", quote)]
        parts = [part for part in parts if part]
        ok = bool(parts)
        position, covered = 0, set()
        for part in parts:
            span = _find_body_passage(haystack, is_body, part, position)
            if span is None:
                ok = False
                break
            covered.update(index for index in range(*span) if is_body[index])
            position = span[1]
        if ok and any(
            max(len(covered - other), len(other - covered)) < MIN_QUOTE_CHARS for other in accepted
        ):
            ok = False
        if ok:
            accepted.append(covered)
        checks[name] = ok
        if quote and not ok:
            unverified.append(name)
    return checks, unverified


@tool(min_scope="READ_ONLY", idempotent=True)
def submit_verdict(
    steps_passage: str,
    expected_passage: str,
    actual_passage: str,
    evidence_passage: str,
    version_passage: str,
    missing: list[str],
    duplicate_numbers: list[int],
    duplicate_reasons: list[str],
    verdict: str,
    next_step: str,
) -> str:
    """Record the pre-flight verdict for the draft bug report.

    Each *_passage is one short passage (one sentence or one line, at most
    200 characters) copied word for word from the draft that proves the item
    is present, or an empty string if the draft does not contain it. Do not
    paraphrase and do not write a passage for something the draft lacks.

    steps_passage: one of the steps someone else can follow.
    expected_passage: the sentence that says what should have happened.
    actual_passage: the sentence that says what happened instead.
    evidence_passage: a log line, command output, or request id.
    version_passage: the version and platform.
    missing: short phrases, what to add before filing; empty if nothing.
    duplicate_numbers: issue numbers from the search that describe the same
    problem; empty if none.
    duplicate_reasons: one sentence per number, same order.
    verdict: exactly one of ready, needs_work, likely_duplicate.
    next_step: one sentence the reporter can act on.
    """

    searches = len(_completed_searches())
    if (
        not _state["fallback"]
        and not _state["seen"]
        and searches < MIN_SEARCHES_WITHOUT_HITS
        and len(_state["calls"]) < MAX_SEARCHES
    ):
        return (
            "rejected: the issue search has found nothing yet "
            f"({searches} completed search). Call search_issues again with 2 or 3 "
            "different keywords, then submit the verdict."
        )
    reasons = list(duplicate_reasons) + [""] * len(duplicate_numbers)
    try:
        _state["verdict"] = Verdict(
            steps_passage=steps_passage,
            expected_passage=expected_passage,
            actual_passage=actual_passage,
            evidence_passage=evidence_passage,
            version_passage=version_passage,
            # Models sometimes write "None" as a list item for an empty list.
            missing=[
                item
                for item in missing
                if item.strip().lower().strip(".") not in ("", "none", "n/a", "nothing")
            ],
            possible_duplicates=[
                Duplicate(number=number, why=reasons[index])
                for index, number in enumerate(duplicate_numbers)
            ],
            verdict=verdict.strip().lower(),
            next_step=next_step,
        )
    except ValidationError as exc:
        _state["verdict_error"] = str(exc)
        return "rejected: " + "; ".join(error["msg"] for error in exc.errors())
    return "verdict recorded"


SEARCH_RULES = (
    "call search_issues with 2 to 4 plain keywords taken from the draft. "
    "If a search finds nothing useful, search again with different "
    "keywords, at most three times. Do not invent issue numbers."
)

PASSAGE_RULES = (
    "Judge only what the "
    "draft actually says. For each of steps, expected, actual, evidence and "
    "version, copy one short passage word for word from the draft that "
    "proves it is there (one sentence or one line); if the draft does not "
    "say it, leave that passage empty. A description of what went wrong is "
    "not an expected result: expected_passage must be a sentence about what "
    "should have happened. "
    "Use likely_duplicate only when an issue from the "
    "search describes the same problem; list only issue numbers that appear "
    "in the search results."
)

MAIN_INSTRUCTIONS = (
    "You pre-flight bug reports in two steps. Step 1: read the draft and "
    + SEARCH_RULES
    + " Step 2: call submit_verdict exactly once. "
    + PASSAGE_RULES
    + " When submit_verdict answers 'verdict recorded', repeat the verdict "
    "in one sentence and stop. If it answers 'rejected', do what it says "
    "and call it again."
)

# Used only when the main turn ended without a verdict.
VERDICT_INSTRUCTIONS = (
    "You pre-flight bug reports. Read the draft and the issues the search "
    "returned, then call submit_verdict exactly once. "
    + PASSAGE_RULES
    + " After the tool call, repeat the verdict in one sentence."
)


# OpenMinion 0.1.25 adds a `task_update` argument to the model's first tool
# call of a turn. The runtime rejects it, and replaces the whole turn with a
# canned clarify message, in three cases seen here (FINDINGS.md):
#   - operation "start" without `objective` (optional in the schema);
#   - `user_quote` longer than 2048 characters (the model quotes the whole
#     user message);
#   - `user_quote` that is not an exact substring of the user message.
# So every user message starts with one fixed short line, and this sentence
# tells the model to quote exactly that line. The wording matters: three
# other wordings were measured and were worse (FINDINGS.md, 19:22-19:52).
FIRST_LINE = "Pre-flight this draft bug report."
TASK_UPDATE_HINT = (
    " If your tool call carries a task_update: use operation start, set "
    f"user_quote to exactly '{FIRST_LINE}' and nothing else, and always "
    "include objective, one sentence restating the request."
)
CANNED_CLARIFY = "could not safely update the task conditions"
MAX_ATTEMPTS = 3


def run_turn(make_agent, message: str, *, session_id: str, timeout: int, done) -> tuple:
    """Run one forced-tool turn; retry in a fresh session if the runtime
    answered with its canned clarify message instead of running the tool.

    `done()` says whether the tool actually ran. Returns (result, attempts).
    """

    result = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        with make_agent(f"{session_id}-{attempt}") as agent:
            result = agent.run(message, timeout_seconds=timeout)
        if done() or CANNED_CLARIFY not in (result.text or ""):
            return result, attempt
    return result, MAX_ATTEMPTS


class SearchUnavailable(RuntimeError):
    """No issue search got an answer, so duplicates were not checked."""


class VerdictNotSubmitted(RuntimeError):
    """The model finished the verdict turn without a valid submit_verdict call."""


def settle(verdict: Verdict, seen: dict, checks: dict[str, bool]) -> tuple[str, list[dict], list[int]]:
    """Apply the rules the application owns to the model's verdict.

    `checks` comes from verify_quotes. Returns (final verdict, confirmed
    duplicates, dropped issue numbers).

    - A duplicate counts only if the search tool returned that issue number.
    - likely_duplicate with no confirmed duplicate is downgraded.
    - ready with a confirmed duplicate becomes likely_duplicate: the model
      listed an issue as possibly the same, so a person reads it first.
    - ready with a failed core check (steps, expected, actual, evidence) is
      downgraded to needs_work. So is ready when the model itself listed
      something as missing, other than the version or platform: the two
      statements contradict each other, and a person should look.
    """

    confirmed, dropped = [], []
    for duplicate in verdict.possible_duplicates:
        hit = seen.get(duplicate.number)
        if hit:
            confirmed.append({"number": duplicate.number, "why": duplicate.why, **hit})
        else:
            dropped.append(duplicate.number)

    blocking = [item for item in verdict.missing if not re.search(r"version|platform", item.lower())]
    complete = all(checks[name] for name in CORE_CHECKS) and not blocking
    final = verdict.verdict
    if final == "likely_duplicate" and not confirmed:
        final = "ready" if complete else "needs_work"
    if final == "ready" and confirmed:
        final = "likely_duplicate"
    if final == "ready" and not complete:
        final = "needs_work"
    return final, confirmed, dropped


def next_step_for(final: str, confirmed: list[dict], missing: list[str]) -> str:
    """The next step when the application changed the model's verdict; the
    model's own sentence was written for a different verdict."""

    if final == "likely_duplicate":
        numbers = ", ".join(f"#{item['number']}" for item in confirmed)
        return f"Read {numbers} before filing. If one describes the same problem, add your data there instead of opening a new issue."
    if final == "needs_work":
        return "Add what is listed under \"missing\" to the draft, then run the check again."
    return "No duplicate was confirmed in the search results and the core items are present; read the draft once more and file it."


def check(draft: str, *, repo: str, agent_id: str | None, timeout: int, debug: bool = False) -> dict:
    _state.update(repo=repo, calls=[], seen={}, verdict=None, verdict_error=None, fallback=False)
    session_id = "repro-check-" + uuid.uuid4().hex[:12]
    request = f"{FIRST_LINE}\n\nRepository: {repo}\n\nDraft bug report:\n\n{draft}"

    # Main turn: two tools, first call forced to search_issues. The runtime
    # handles its task_update argument in the model's first response of a
    # turn; submit_verdict comes in a later response and did not carry it.
    main_turn, main_attempts = run_turn(
        lambda sid: Agent(
            agent_id=agent_id,
            instructions=MAIN_INSTRUCTIONS + TASK_UPDATE_HINT,
            tools=[search_issues, submit_verdict],
            forced_tools=["search_issues"],
            session_id=sid,
        ),
        request,
        session_id=session_id + "-main",
        timeout=timeout,
        done=lambda: bool(_state["calls"]),
    )

    if debug:
        print("--- main turn ---")
        print(main_turn.text)
        print("calls:", _state["calls"], "attempts:", main_attempts)

    # Fallback: the model searched and stopped without a verdict. Ask for it
    # in a second turn that gets the draft and the search results again, so
    # it does not depend on session history.
    last_turn, fallback_attempts = main_turn, 0
    if _state["verdict"] is None:
        _state["fallback"] = True
        found = "\n".join(
            f"#{number} [{hit['state']}] {hit['title']}"
            for number, hit in sorted(_state["seen"].items())
        )
        last_turn, fallback_attempts = run_turn(
            lambda sid: Agent(
                agent_id=agent_id,
                instructions=VERDICT_INSTRUCTIONS + TASK_UPDATE_HINT,
                tools=[submit_verdict],
                forced_tools=["submit_verdict"],
                session_id=sid,
            ),
            f"{request}\n\nIssues the search returned:\n{found or 'none'}",
            session_id=session_id + "-verdict",
            timeout=timeout,
            done=lambda: _state["verdict"] is not None,
        )

    if not _completed_searches():
        errors = ", ".join(str(call.get("error")) for call in _state["calls"]) or "the model never searched"
        raise SearchUnavailable(errors)
    verdict: Verdict | None = _state["verdict"]
    if verdict is None:
        raise VerdictNotSubmitted(_state["verdict_error"] or last_turn.text)
    checks, unverified = verify_quotes(verdict, draft)
    final, confirmed, dropped = settle(verdict, _state["seen"], checks)
    missing = list(verdict.missing)
    for name in CHECKS:
        if not checks[name] and not any(name in item.lower() for item in missing):
            missing.append(f"{name}: no passage in the draft shows it")

    return {
        "repo": repo,
        "session_id": session_id,
        "verdict": final,
        "model_verdict": verdict.verdict,
        "checklist": checks,
        "quotes": {name: getattr(verdict, f"{name}_passage") for name in CHECKS},
        "unverified_quotes": unverified,
        "missing": missing,
        "duplicates": confirmed,
        "dropped_unverified_issue_numbers": dropped,
        "next_step": verdict.next_step if final == verdict.verdict else next_step_for(final, confirmed, missing),
        "model_next_step": verdict.next_step,
        "searches": _state["calls"],
        "attempts": {"main": main_attempts, "fallback": fallback_attempts},
        "main_turn_text": main_turn.text,
    }


def render(result: dict) -> str:
    marks = {True: "yes", False: "NO"}
    lines = [f"verdict: {result['verdict']}", "", "checklist:"]
    for name, ok in result["checklist"].items():
        quote = " ".join(result["quotes"][name].split())
        shown = f'  "{quote[:70]}{"..." if len(quote) > 70 else ""}"' if ok else ""
        lines.append(f"  {name:9} {marks[ok]:3}{shown}")
    if result["unverified_quotes"]:
        lines += ["", "passages the model gave that were not accepted (not in the draft, or already used for another item; counted as NO): " + ", ".join(result["unverified_quotes"])]
    if result["missing"]:
        lines += ["", "missing:"] + [f"  - {item}" for item in result["missing"]]
    lines += ["", f"searches: {len(result['searches'])}"]
    for call in result["searches"]:
        note = f" ({call['all_keywords']} with all keywords)" if call.get("any_keyword") else ""
        if call.get("any_keyword_error"):
            note += f" (the any-keyword search failed: {call['any_keyword_error']})"
        lines.append(f"  - {call['query']!r}: {call.get('hits', call.get('error'))}{note}")
    if result["duplicates"]:
        lines += ["", "possible duplicates (verified against the search results):"]
        lines += [f"  - #{d['number']} [{d['state']}] {d['title']}\n      {d['why']}\n      {d['url']}" for d in result["duplicates"]]
    else:
        lines += ["", "possible duplicates: none"]
    if result["dropped_unverified_issue_numbers"]:
        lines += ["", "dropped (the model named issues the search never returned): " + ", ".join(f"#{n}" for n in result["dropped_unverified_issue_numbers"])]
    attempts = result["attempts"]
    lines += ["", f"next step: {result['next_step']}"]
    if result.get("model_next_step") and result["model_next_step"] != result["next_step"]:
        lines += [f"  (the model's sentence, written for its own verdict \"{result['model_verdict']}\": {result['model_next_step']})"]
    lines += [f"turn attempts: main {attempts['main']}, fallback verdict turn {attempts['fallback']}", f"session: {result['session_id']}"]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("draft", type=pathlib.Path, help="Path to the draft bug report")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="owner/name on GitHub")
    parser.add_argument("--agent", default=None, help="Configured agent id")
    parser.add_argument("--timeout", type=int, default=180, help="Seconds per turn")
    parser.add_argument("--runs-dir", type=pathlib.Path, default=pathlib.Path("runs"))
    parser.add_argument("--verbose", action="store_true", help="Show runtime logs")
    parser.add_argument("--debug", action="store_true", help="Print the main turn text and the searches")
    args = parser.parse_args()

    if not args.verbose:
        logging.disable(logging.INFO)
    draft = args.draft.read_text(encoding="utf-8")
    if not draft.strip():
        print("the draft is empty")
        return 2

    try:
        result = check(draft, repo=args.repo, agent_id=args.agent, timeout=args.timeout, debug=args.debug)
    except ConfigManagerError as exc:
        print(f"no OpenMinion configuration: {exc}")
        print("Run `openminion setup --provider gemini --model <model> --no-chat` in this directory first (it needs a provider key). See README, Setup.")
        return 5
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}")
        return 3
    except VerdictNotSubmitted as exc:
        print(f"the model did not submit a valid verdict: {exc}")
        return 4
    except SearchUnavailable as exc:
        print(f"no verdict: the issue search failed ({exc}), so duplicates were not checked. Try again later.")
        return 6

    print(render(result))
    args.runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.runs_dir / f"{stamp}-{args.draft.stem}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
