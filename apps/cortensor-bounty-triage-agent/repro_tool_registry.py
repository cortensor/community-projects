"""Offline registry comparisons for OpenMinion 0.1.27, issues #1233 and #1234."""
import json
from importlib.metadata import version
from typing import Annotated
from unittest.mock import patch

from openminion import tool
from openminion.modules.tool.base import ToolExecutionContext
from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call
from pydantic import AfterValidator

from agent import fetch_github_issue


def execute(fn, **args):
    result = execute_tool_spec_call(
        tool=fn.tool_decl, arguments=args,
        context=ToolExecutionContext(channel="console", target="local"),
    )
    assert result.ok, result.error
    return result


def check_app():
    with patch("agent.httpx.Client") as client:
        get = client.return_value.__enter__.return_value.get
        get.return_value.json.return_value = {
            "title": "Example", "state": "open", "comments": 0,
            "labels": [{"name": "bounty"}],
        }
        args = dict(repo="demo/repo", issue_number=541)
        expected = fetch_github_issue(**args)
        actual = execute(fetch_github_issue, **args)
        assert get.call_count == 2
        assert actual.data == expected, actual.data
        print("GitHub fixture: all", len(expected), "fields retained")


def check_page():
    seen = []

    def zero_based(page: int) -> int:
        seen.append(page)
        return page - 1

    @tool(min_scope="READ_ONLY", idempotent=True)
    def issues(page: Annotated[int, AfterValidator(zero_based)]) -> str:
        return f"index={page}"

    assert issues.tool_decl.handler({"page": 3}) == "index=2"
    assert seen == [3]
    seen.clear()
    actual = execute(issues, page=3).data["result"]
    print("#1233 expected index=2, observed", actual, "validator inputs", seen)
    assert (actual, seen) in [("index=2", [3]), ("index=1", [3, 2])]


def check_records():
    @tool(min_scope="READ_ONLY", idempotent=True)
    def compare_backends(control: bool) -> dict:
        name, locations = ("backend", "regions") if control else ("provider", "endpoints")
        return {"ok": True, "data": {"candidates": [
            {name: "alpha", locations: ["east"], "score": 9},
            {name: "beta", locations: ["west"], "score": 7},
        ]}}

    for control in (True, False):
        expected = compare_backends(control)["data"]
        actual = execute(compare_backends, control=control)
        assert json.loads(actual.content) == actual.data
        print("#1234", "control" if control else "original", actual.data)
        if control or actual.data != {"candidates": [{"score": 9}, {"score": 7}]}:
            assert actual.data == expected


if __name__ == "__main__":
    from contextlib import chdir
    from tempfile import TemporaryDirectory

    # Keep SDK artifact databases and session paths out of the checkout.
    with TemporaryDirectory() as workspace, chdir(workspace):
        print("OpenMinion", version("openminion"), "Pydantic", version("pydantic"))
        check_app()
        check_page()
        check_records()
