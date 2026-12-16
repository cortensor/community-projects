"""Posting a report is the only outward write. The model may request it; the code owns the text; a human approves."""
from __future__ import annotations

import sys
from typing import Any, Callable

from openminion import Agent, ProviderError, TurnTimeoutError, tool

from . import github, store
from .agent import config_path
from .report import comment_markdown

Log = Callable[[str], None]


def report_body(n: int) -> str:
    v, case = store.read_verdict(n), store.read_case(n)
    if not v or not case:
        raise SystemExit(f"no recorded verdict for #{n}")
    return comment_markdown(v, case)


def terminal_approval(preview_for: Callable[[dict], str]) -> Callable[[str, dict[str, Any], str], bool]:
    def ask(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if not sys.stdin.isatty():
            print(f"[approval {approval_id}] {tool_name}: denied (no interactive terminal)")
            return False
        print("\n" + "=" * 72 + f"\n{tool_name} wants to post this to {github.REPO}:\n" + "=" * 72)
        print(preview_for(args))
        print("=" * 72)
        answer = input("Allow this one post? [y/N] ").strip().lower()
        return answer in ("y", "yes")
    return ask


def post_with_approval(n: int, *, model: str | None = None, log: Log = print,
                       approve: Callable[[str, dict[str, Any], str], bool] | None = None) -> str | None:
    body = report_body(n)
    posted: dict[str, str] = {}

    @tool(name="tally_post_report", dangerous=True)
    def tally_post_report(issue: int) -> str:
        """Post Tallyman's recorded acceptance report as a comment on the given issue."""
        if issue != n:
            return f"refused: this session may only post to #{n}"
        url = github.post_comment(issue, report_body(issue))
        posted["url"] = url
        return f"posted: {url}"

    gate = approve or terminal_approval(lambda args: report_body(int(args.get("issue", n))))
    agent = Agent(config_path=config_path(), model=model, tools=[tally_post_report],
                  forced_tools=["tally_post_report"], name="tallyman-publisher",
                  instructions="You publish Tallyman reports. Call tally_post_report with the issue number you are given.")
    try:
        with agent:
            agent.run(f"Publish the recorded acceptance report for issue #{n}.", session_id=f"tallyman-publish-{n}",
                      approval_callback=gate, timeout_seconds=300)
    except (ProviderError, TurnTimeoutError) as exc:
        log(f"#{n}: publishing turn failed: {exc}")
    if posted:
        store.write_json(store.results_dir(n) / "posted.json", {"url": posted["url"], "body_sha256": store.sha256_text(body)})
        log(f"#{n}: posted {posted['url']}")
        return posted["url"]
    log(f"#{n}: nothing posted")
    return None
