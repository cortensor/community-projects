"""BriefRadar — a public-data research brief agent on the OpenMinion 0.1 SDK.

Workflow (one repeatable run):
  1. One `collect_research` tool call gathers live public stats for every
     repo on the local watchlist (GitHub REST API, no token) plus the
     current Hacker News top stories (public Firebase API). Granular
     read tools stay available for follow-up questions.
  2. The model calls the ``dangerous`` write tool ``save_brief``, gated by
     an explicit approval callback; the tool renders the markdown brief
     from the collected data (so no number in it is model-generated) and
     returns the full text.
  3. A second turn in the SAME session verifies one number from the brief
     against fresh data via the granular ``fetch_github_repo`` tool.

Run it:
    python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
    ollama serve &  ollama pull qwen2.5:1.5b
    export OPENMINION_HOME="$PWD"
    .venv/bin/openminion setup --provider ollama --model qwen2.5:1.5b --no-chat
    .venv/bin/python brief_radar.py

No API keys are required: inference is a local Ollama model and every data
source is a keyless public API.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, ProviderError, tool

ROOT = Path(__file__).resolve().parent
BRIEFS_DIR = ROOT / "briefs"
WATCHLIST_PATH = ROOT / "watchlist.txt"
HTTP_HEADERS = {"User-Agent": "BriefRadar/0.1 (OpenMinion SDK demo)"}
HTTP_TIMEOUT = 45  # seconds per request; the sandbox egress proxy is slow


# --------------------------------------------------------------------------
# Plain helpers (kept separate from the @tool wrappers so they stay unit
# testable without the runtime).
# --------------------------------------------------------------------------

def _get_json(url: str):
    # One retry: the sandbox egress proxy intermittently stalls a request
    # past the timeout (observed repeatedly for the HN API), and a single
    # retry turns most of those into successes.
    last_exc = None
    for _attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_exc = exc
    raise last_exc


def _read_watchlist() -> list[str]:
    repos = []
    for line in WATCHLIST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            repos.append(line)
    return repos


def _fetch_github_repo(repo: str) -> dict:
    data = _get_json(f"https://api.github.com/repos/{repo}")
    return {
        "repo": data.get("full_name", repo),
        "description": data.get("description"),
        "stars": data.get("stargazers_count"),
        "forks": data.get("forks_count"),
        "open_issues": data.get("open_issues_count"),
        "language": data.get("language"),
        "license": (data.get("license") or {}).get("spdx_id"),
        "pushed_at": data.get("pushed_at"),
        "html_url": data.get("html_url"),
    }


def _fetch_hackernews_top(limit: int = 5) -> list[dict]:
    ids = _get_json("https://hacker-news.firebaseio.com/v0/topstories.json")
    stories = []
    for story_id in ids[: max(1, min(limit, 10))]:
        item = _get_json(
            f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
        )
        stories.append(
            {
                "title": item.get("title"),
                "score": item.get("score"),
                "by": item.get("by"),
                "url": item.get("url"),
            }
        )
    return stories


def _collect_research(limit: int = 5) -> dict:
    """One-shot gather: watchlist stats + HN top stories in a single call.

    Exists because every extra LLM round trip re-sends a multi-thousand
    token prompt; on CPU-only inference that is the dominant cost, so the
    hot path batches the reads into one tool call. The granular tools stay
    available for follow-up questions.
    """
    repos = []
    for repo in _read_watchlist():
        try:
            repos.append(_fetch_github_repo(repo))
        except (urllib.error.URLError, KeyError, ValueError) as exc:
            repos.append({"repo": repo, "error": str(exc)})
    try:
        hn = _fetch_hackernews_top(limit)
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        hn = [{"error": str(exc)}]
    data = {"repos": repos, "hackernews_top": hn}
    global _LAST_COLLECT
    _LAST_COLLECT = data
    return data


_LAST_COLLECT: dict | None = None


def _render_brief(data: dict) -> str:
    """Render the markdown brief from collected data, deterministically.

    The brief is rendered by the tool, not written freehand by the model:
    measured live, a 1.5B local model collects the data correctly and
    then *claims* it saved a brief it never wrote (and hallucinates the
    summary numbers). Rendering tool-side means every number in the
    brief comes from the API responses, never from the model.
    """
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"# BriefRadar brief — {now}", "", "## Repositories", ""]
    lines.append("| Repository | Stars | Forks | Open issues | Language | Last push |")
    lines.append("|---|---|---|---|---|---|")
    for r in data.get("repos", []):
        if "error" in r:
            lines.append(f"| {r.get('repo', '?')} | _error: {r['error']}_ | | | | |")
        else:
            lines.append(
                f"| {r['repo']} | {r['stars']} | {r['forks']} | "
                f"{r['open_issues']} | {r['language']} | {r['pushed_at']} |"
            )
    lines += ["", "## Hacker News top stories", ""]
    for s in data.get("hackernews_top", []):
        if "error" in s:
            lines.append(f"- _error: {s['error']}_")
        else:
            lines.append(f"- [{s['title']}]({s['url']}) — {s['score']} pts by {s['by']}")
    lines.append("")
    return "\n".join(lines)


def _save_brief(filename: str, content: str) -> Path:
    name = Path(filename).name  # strip any directories the model invents
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.md", name):
        raise ValueError(f"refusing unsafe brief filename: {filename!r}")
    BRIEFS_DIR.mkdir(exist_ok=True)
    path = BRIEFS_DIR / name
    path.write_text(content, encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# OpenMinion tools. Read-only tools are marked idempotent + READ_ONLY scope;
# the write tool is marked dangerous and only runs after approval.
# --------------------------------------------------------------------------

# NOTE on the extra parameters below: the SDK builds each tool's args
# model with extra="forbid", and small local models driving the fallback
# tool-call strategy tend to leak runtime-envelope fields into tool calls
# (observed live: `task='produce research brief'` and
# `additionalProperties=False` on collect_research, which failed
# validation and cost a whole turn). Declaring those two fields as
# optional parameters on every tool makes the calls validate; the
# values are ignored.
@tool(min_scope="READ_ONLY", idempotent=True)
def read_watchlist(task: str = "", additionalProperties: bool = False) -> str:
    """Return the GitHub repositories on the local watchlist, one per line."""
    repos = _read_watchlist()
    return "\n".join(repos) if repos else "(watchlist is empty)"


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_github_repo(
    repo: str, task: str = "", additionalProperties: bool = False
) -> str:
    """Fetch live public stats (stars, forks, issues, last push) for one
    GitHub repository given as 'owner/name'."""
    try:
        return json.dumps(_fetch_github_repo(repo.strip()))
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        return f"error fetching {repo}: {exc}"


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_hackernews_top(
    limit: int = 5, task: str = "", additionalProperties: bool = False
) -> str:
    """Fetch the current top Hacker News stories (title, score, author)."""
    try:
        return json.dumps(_fetch_hackernews_top(limit))
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        return f"error fetching hacker news: {exc}"


@tool(min_scope="READ_ONLY", idempotent=True)
def collect_research(task: str = "", additionalProperties: bool = False) -> str:
    """Collect everything for today's brief in ONE call: live stats for
    every watchlist repository plus the current Hacker News top stories.
    Prefer this over the individual fetch tools for the main workflow."""
    return json.dumps(_collect_research())


@tool(dangerous=True)
def save_brief(
    filename: str = "latest.md",
    task: str = "",
    additionalProperties: bool = False,
) -> str:
    """Save today's brief under briefs/. The brief is rendered from the
    data collected by collect_research in this session (call that first).
    Only plain .md filenames are accepted; the write happens only after
    human/policy approval. Returns the full brief text."""
    if _LAST_COLLECT is None:
        return (
            "error: no research collected yet in this session - "
            "call collect_research first, then save_brief."
        )
    content = _render_brief(_LAST_COLLECT)
    path = _save_brief(filename, content)
    return f"saved {path.name} ({path.stat().st_size} bytes):\n\n{content}"


# --------------------------------------------------------------------------
# Approval policy for the demo: approve the brief write, deny everything
# else dangerous, and log every decision so the run transcript shows the
# permission gate firing.
# --------------------------------------------------------------------------

def approval_callback(tool_name: str, args: dict, approval_id: str) -> bool:
    approved = tool_name == "save_brief"
    print(
        f"  [approval] tool={tool_name} id={approval_id} "
        f"-> {'APPROVED' if approved else 'DENIED'}"
    )
    return approved


INSTRUCTIONS = (
    "You are BriefRadar, a research assistant. Use the tools to gather facts; "
    "never invent numbers. Workflow: (1) call collect_research ONCE to get "
    "repository stats and Hacker News stories, (2) call save_brief with "
    "filename 'latest.md' - the tool renders and saves the brief from the "
    "collected data and returns its full text, (3) reply with a 3-sentence "
    "summary of the brief you saved. Use the individual fetch tools only "
    "if a follow-up question needs fresher data for one specific repository."
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session",
        default=None,
        help="Session id (default: brief-radar-<UTC timestamp>)",
    )
    parser.add_argument(
        "--model-choice",
        action="store_true",
        help="Do not force the first tool call; let the model decide.",
    )
    args = parser.parse_args()

    session_id = args.session or "brief-radar-" + datetime.now(
        timezone.utc
    ).strftime("%Y%m%d-%H%M%S")
    forced = [] if args.model_choice else ["collect_research"]

    print(f"[BriefRadar] session={session_id}")
    try:
        with Agent(
            instructions=INSTRUCTIONS,
            tools=[
                collect_research,
                read_watchlist,
                fetch_github_repo,
                fetch_hackernews_top,
                save_brief,
            ],
            forced_tools=forced,
            session_id=session_id,
        ) as agent:
            print("[turn 1] research + write the brief")
            result = agent.run(
                "Produce today's research brief from the watchlist and the "
                "current Hacker News top stories, and save it.",
                approval_callback=approval_callback,
            )
            print(result.text)
            print(
                f"[turn 1] run_state={result.run_state} "
                f"session={result.session_id} stats={result.stats}"
            )

            print("[turn 2] follow-up inside the same session")
            # Turn 2 runs through a second Agent handle on the SAME
            # session, with the verification tool forced: measured live,
            # the 1.5B model otherwise *narrates* the fetch ("I will start
            # by fetching...") and the turn closes without executing it.
            with Agent(
                instructions=INSTRUCTIONS,
                tools=[
                    collect_research,
                    read_watchlist,
                    fetch_github_repo,
                    fetch_hackernews_top,
                    save_brief,
                ],
                forced_tools=["fetch_github_repo"],
                session_id=session_id,
            ) as verifier:
                result2 = verifier.run(
                    "Verify one number from the brief you saved with fresh "
                    "data: fetch the current stats for 'ollama/ollama' and "
                    "state its current star count, the star count recorded "
                    "in the brief, and whether they match.",
                    approval_callback=approval_callback,
                )
            print(result2.text)
            print(
                f"[turn 2] run_state={result2.run_state} "
                f"session={result2.session_id} stats={result2.stats}"
            )
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1

    brief = BRIEFS_DIR / "latest.md"
    if brief.exists():
        print(f"[done] brief on disk: {brief} ({brief.stat().st_size} bytes)")
        return 0
    print("[done] WARNING: briefs/latest.md was not created")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
