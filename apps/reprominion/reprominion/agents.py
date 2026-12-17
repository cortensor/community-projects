"""OpenMinion agents, instructions, and @tool definitions for ReproMinion."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from openminion import tool

from .github_issue import fetch_issue
from .models import RunResult
from .sandbox import Sandbox, format_run_log

# ---------------------------------------------------------------------------
# Instructions
# ---------------------------------------------------------------------------

INTAKE_INSTRUCTIONS = (
    "You are ReproMinion's issue intake agent. You have one READ_ONLY tool, "
    "fetch_github_issue. Call fetch_github_issue with the repository and issue "
    "number from the user's message. After the tool returns, reply with three "
    "short bullets: (1) issue title, (2) the symptom in one sentence, (3) the "
    "affected component and version. Do not propose a fix and do not call any "
    "other tool."
)

REPRO_SKILL_ID = "issue-reproduction"

SKILL_SCOUT_INSTRUCTIONS = (
    "You are ReproMinion's skill scout. Use the skill.get tool to load the "
    "stored skill whose skill_id is 'issue-reproduction' (omit version_hash). "
    "Then reply with the skill's Hard rules and Procedure step titles, one per "
    "line, verbatim where possible. If the skill is unavailable, say exactly "
    "SKILL_UNAVAILABLE and why."
)

MEMORY_RECALL_INSTRUCTIONS = (
    "You are ReproMinion's memory librarian. You have memory.search. Call "
    "memory.search starting with the query terms repro recipe reprominion "
    "<repo> issue <number>. If prior repro recipes are returned, summarize in "
    "at most two sentences what script approach worked before. If nothing "
    "relevant is returned, reply exactly: no prior recipe. Do not call any "
    "other tool."
)

MEMORY_SAVE_INSTRUCTIONS = (
    "You are ReproMinion's memory librarian. You have memory.write. Save the "
    "verified reproduction recipe described by the user as one memory record "
    "using record_type='fact', the exact key given by the user, a short title, "
    "the recipe summary as content, and the listed tags. Call memory.write "
    "exactly once, then reply with one sentence confirming what was saved. "
    "Do not call any other tool."
)

PLANNER_INSTRUCTIONS = """\
You are ReproMinion's reproduction planner. Given a GitHub issue for the Python
package `openminion`, you write the smallest self-contained Python script that
reproduces the reported bug deterministically on the pinned version.

Hard rules for the script:
1. Offline and self-contained: stdlib + the pinned package + pydantic only. No
   network, no subprocess, no model/provider calls, no API keys, no environment
   variables.
2. Assert the EXPECTED (correct) behaviour so the script FAILS (AssertionError
   or non-zero exit) exactly when the bug is present. Use explicit asserts with
   messages that quote the buggy values, e.g. assert seen == [3], f"validator
   ran twice: {seen}".
3. Print a short final line `OK: bug not reproduced on <package>==<version>`
   when every assertion passes.
4. No absolute paths, no writes outside the current directory, no eval/exec,
   no subprocess/socket/urllib/requests.
5. Keep it under 60 lines. Prefer the smallest snippet from the issue. Only
   import APIs you are confident exist on the pinned version. If the issue
   includes a no-model reproduction snippet, use it as the basis and add
   assertions for the expected behaviour.
6. Deterministic: no timestamps, randomness, or sleeps in asserted values.

How to fill the ReproPlan JSON object:
- title: the issue title (string)
- bug_summary: one or two sentences describing the wrong behaviour (string)
- package: exactly the pinned package name from the prompt (string)
- version: exactly the pinned version from the prompt (string)
- script: the complete Python source as a single JSON string (real newlines)
- expectation: what correct behaviour the script asserts (string)
- criteria: array of deterministic pass rules evaluated against the run. Use
  [{"kind": "exit_nonzero"}] for a failing-assert reproduction. You may add
  {"kind": "combined_contains", "value": "exact text"} only if the script
  always prints that exact text.
- hypothesis: one or two sentences on why this script should trigger the bug
- risk_notes: optional caveat (string)

Return ONLY the JSON object matching ReproPlan; no prose and no markdown fences.
Required JSON keys (exact spelling): bug_summary, script, expectation, criteria,
hypothesis, title, package, version. Do NOT use keys such as verdict, rationale,
answer, or task_update.
"""

VERIFIER_INSTRUCTIONS = (
    "You are ReproMinion's determinism verifier. You have one tool, "
    "run_repro_script. Call it once with run_label='verify' to execute the "
    "recorded reproduction script a second time in a clean sandbox directory. "
    "Then compare the second run with the first run summary in the user "
    "message: the failure signature and exit code must match. Reply with one "
    "line: DETERMINISTIC or NON_DETERMINISTIC, the second exit code, and a "
    "one-sentence reason. Do not call any other tool and do not edit files."
)

PUBLISH_INSTRUCTIONS = (
    "You are ReproMinion's publishing gate. You have one tool, "
    "publish_comment. Call publish_comment once with the repository, issue "
    "number, and a concise Markdown comment reporting the reproduction "
    "verdict (verdict, pinned package version, minimal steps, observed result, "
    "and that this is an automated ReproMinion report). Use the exact verdict "
    "and version from the user message. Then reply with the tool result. Do "
    "not call any other tool."
)

# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def make_fetch_tool(cache_dir: Path, token: str | None = None):
    """READ_ONLY tool: fetch a GitHub issue through the REST API and cache it."""

    cache = Path(cache_dir)

    @tool(name="fetch_github_issue", min_scope="READ_ONLY", idempotent=True)
    def fetch_github_issue(repo: str, number: int) -> str:
        """Fetch one GitHub issue (title, body, state, labels) via the GitHub REST API."""

        data = fetch_issue(repo, number, token=token)
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "issue.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        preview = {
            "repo": data["repo"],
            "number": data["number"],
            "title": data["title"],
            "state": data["state"],
            "labels": data["labels"],
            "body": data["body"],
        }
        return json.dumps(preview, ensure_ascii=True)

    return fetch_github_issue


def make_publish_tool(out_dir: Path):
    """Dangerous tool: approval-gated issue comment publishing (dry-run by default)."""

    target_dir = Path(out_dir)

    @tool(
        name="publish_comment",
        min_scope="WRITE_SAFE",
        dangerous=True,
        idempotent=False,
    )
    def publish_comment(repo: str, issue_number: int, body: str) -> str:
        """Publish a comment on a GitHub issue. Requires approval; dry-run unless REPROMINION_ALLOW_POST=1."""

        target_dir.mkdir(parents=True, exist_ok=True)
        draft = target_dir / "comment.draft.md"
        draft.write_text(
            f"<!-- ReproMinion draft for {repo}#{issue_number} -->\n\n{body}\n",
            encoding="utf-8",
        )
        allow_post = os.environ.get("REPROMINION_ALLOW_POST") == "1"
        token = (os.environ.get("GITHUB_TOKEN") or "").strip()
        if not (allow_post and token):
            return (
                "DRY_RUN: comment not posted (REPROMINION_ALLOW_POST is not 1). "
                f"Draft saved to {draft}."
            )
        url = f"https://api.github.com/repos/{repo}/issues/{issue_number}/comments"
        request = urllib.request.Request(
            url,
            data=json.dumps({"body": body}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "reprominion/0.1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return f"POSTED: comment id {payload.get('id')} at {payload.get('html_url')}"
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            return f"POST_FAILED: {exc}"

    return publish_comment


class VerifyRecorder:
    """Shared holder the verifier tool writes its second-run result into."""

    def __init__(self) -> None:
        self.result: RunResult | None = None
        self.sandbox_dir: str = ""
        self.python: str = ""

    def as_dict(self) -> dict[str, Any]:
        if self.result is None:
            return {}
        return {
            "exit_code": self.result.exit_code,
            "timed_out": self.result.timed_out,
            "duration_s": self.result.duration_s,
            "stdout": self.result.stdout[-4000:],
            "stderr": self.result.stderr[-4000:],
        }


def make_run_script_tool(
    *,
    sandbox: Sandbox,
    python_path: str,
    script: str,
    timeout_s: float,
    run_dir: Path,
    log_path: Path,
    recorder: VerifyRecorder,
):
    """WRITE_SAFE tool: re-run the recorded repro script in a clean directory."""

    @tool(name="run_repro_script", min_scope="WRITE_SAFE", idempotent=True)
    def run_repro_script(run_label: str = "verify") -> str:
        """Re-run the recorded reproduction script in the sandbox and return exit code and output."""

        del run_label
        result = sandbox.run_script(
            python_path, run_dir, script, timeout_s, log_path=log_path
        )
        recorder.result = result
        recorder.sandbox_dir = str(run_dir)
        recorder.python = str(python_path)
        blockers = []
        if result.timed_out:
            blockers.append(f"timed out after {timeout_s:.0f}s")
        return (
            f"second run finished: exit_code={result.exit_code} "
            f"timed_out={result.timed_out} duration_s={result.duration_s}\n"
            + format_run_log(result)
        )[-6000:]

    return run_repro_script


def callable_names(tools: list[Any]) -> list[str]:
    """Best-effort names for logging."""

    names = []
    for item in tools:
        if isinstance(item, str):
            names.append(item)
        else:
            decl = getattr(item, "tool_decl", None)
            names.append(str(getattr(decl, "name", item)))
    return names
