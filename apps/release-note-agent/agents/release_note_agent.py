"""Draft a release note from a git repository's recent commits.

Two read-only tools gather the facts. One write tool saves the note, and the
OpenMinion policy pauses before it runs so a person approves the write.

Run it against any git checkout:
    python agents/release_note_agent.py /path/to/repo
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from openminion import Agent, ProviderError, tool


def _log_call(name: str, detail: str = "") -> None:
    with open("/tmp/tool-calls.log", "a", encoding="utf-8") as handle:
        handle.write(f"{name} {detail}\n")


def _git(repo: str, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if result.returncode != 0:
        return f"git failed: {result.stderr.strip()[:200]}"
    return result.stdout.strip()


@tool(min_scope="READ_ONLY", idempotent=True)
def recent_commits(repo: str, count: int = 8) -> str:
    """Return the most recent commit subjects, one per line, newest first."""

    out = _git(repo, "log", f"-{count}", "--pretty=%s")
    _log_call("recent_commits", f"count={count} chars={len(out)}")
    return out


@tool(min_scope="READ_ONLY", idempotent=True)
def changed_files(repo: str, count: int = 8) -> str:
    """Return the files touched by the most recent commits, with change counts."""

    return _git(repo, "log", f"-{count}", "--name-only", "--pretty=format:") or "no files"


@tool(dangerous=True)
def save_release_note(path: str, body: str) -> str:
    """Write the finished release note to a file. Requires approval."""

    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body.rstrip() + "\n", encoding="utf-8")
    return f"wrote {len(body)} characters to {target}"


INSTRUCTIONS = (
    "You write release notes from real commit history. Call recent_commits and "
    "changed_files, use only what they return, and never invent commits or versions. "
    "Then answer with at most three short bullets and call save_release_note once "
    "with those bullets as the body."
)


def ask_approval(tool_name: str, args: dict, approval_id: str, assume_yes: bool) -> bool:
    print(f"\n[approval] {tool_name}")
    for key, value in args.items():
        text = str(value)
        print(f"  {key}: {text if len(text) < 400 else text[:400] + ' ...'}")
    if assume_yes:
        print("  approved by --yes")
        return True
    answer = input("  approve? [y/N] ").strip().lower()
    return answer in {"y", "yes"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", nargs="?", default=".", help="path to a git repository")
    parser.add_argument("--out", default="release-note.md", help="where to save the note")
    parser.add_argument("--count", type=int, default=8, help="how many commits to read")
    parser.add_argument("--yes", action="store_true", help="approve the write without asking")
    parser.add_argument("--agent", default=None, help="configured OpenMinion agent id")
    parser.add_argument("--timeout", type=float, default=180.0, help="seconds allowed per turn")
    args = parser.parse_args()

    approval = lambda name, payload, approval_id: ask_approval(name, payload, approval_id, args.yes)

    try:
        with Agent(
            agent_id=args.agent,
            instructions=INSTRUCTIONS,
            tools=[recent_commits, changed_files, save_release_note],
            forced_tools=["recent_commits"],
            session_id="release-note-demo",
        ) as agent:
            first = agent.run(
                f"Repo: {args.repo}. Write the release note from the last {args.count} "
                f"commits and save it to {args.out}.",
                approval_callback=approval,
                timeout_seconds=args.timeout,
            )
            print("\n--- result ---")
            print(first.text)
            print(f"session={first.session_id}")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        return 1

    print(f"\nnote: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
