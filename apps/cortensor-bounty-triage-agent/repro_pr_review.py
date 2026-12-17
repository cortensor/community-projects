"""Reproduce seven GitHub review observations locally. No network or credentials."""

import json
from unittest.mock import Mock

from openminion.modules.tool.registry import ToolRegistry
from openminion.services.runtime.routine_context import ToolRegistryPreTurnContext
from openminion.tools.github.rest import GithubRestProvider
from openminion.tools.github.schemas import GithubFetchCommentsArgs, GithubListPrsArgs
from openminion.tools.task.pr_review.schemas import build_pr_facts_payload
from openminion.tools.task.routine.dispatcher import (
    GitHubPrReviewHandler,
    run_routine_pre_turn,
)
from openminion.tools.task.routine.schemas import RoutinePayloadV1


def state_filter():
    print("#1261 filter, normalized rows, actionable and newly opened numbers")

    class Local(GithubRestProvider):
        def _request_json(self, *, ctx, path, query):
            return [
                {"number": n, "state": s, "head": {"sha": str(n) * 40}}
                for n, s in [(1, "open"), (2, "closed")]
                if query["state"] in (s, "all")
            ]

        def invoke_tool(self, *, name, args):
            args = GithubListPrsArgs.model_validate(args).model_dump()
            result = self.list_prs(args=args, ctx=None)
            print(
                args["state"],
                [(x["number"], x.get("state")) for x in result["data"]["open_prs"]],
            )
            return result

    for state in ("open", "closed", "all"):
        routine = RoutinePayloadV1(
            config=dict(owner="demo", repo="test", state_filter=state)
        )
        facts = GitHubPrReviewHandler().pre_turn(
            routine=routine, routine_id="r", ctx=Local()
        )
        print([p.number for p in facts.open_prs], facts.newly_opened_prs)


def failed_read():
    print("#1262 missing registry entry versus successful empty response")
    r = RoutinePayloadV1(
        config=dict(owner="demo", repo="test"),
        cursor=dict(seen_pr_numbers=[7, 8], consecutive_failures=2),
    )
    h = GitHubPrReviewHandler()
    missing = ToolRegistryPreTurnContext(registry=ToolRegistry())
    print(missing.invoke_tool(name="github.list_prs", args={})["error"]["code"])
    empty = Mock()
    empty.invoke_tool.return_value = {"ok": True, "data": {"open_prs": []}}
    for ctx in (None, missing, empty):
        facts, error = run_routine_pre_turn(
            handler=h, routine=r, routine_id="r", context=ctx
        )
        if error:
            print("aborted", error["error"])
            continue
        out = h.post_turn(
            routine=r,
            routine_id="r",
            facts=facts,
            outcome_text="<routine_outcome>{}</routine_outcome>",
        )
        print(
            facts.closed_since_last_check,
            out.ok,
            out.updated_routine.cursor.consecutive_failures,
        )


def repeat_poll():
    print("#1263 row count, newly opened, closed since last check, cursor")
    r = RoutinePayloadV1(config=dict(owner="demo", repo="test"))
    h, ctx = GitHubPrReviewHandler(), Mock()
    pr = {"number": 7, "head_sha": "a" * 40}
    for rows in ([pr], [pr], [], [], [pr]):
        ctx.invoke_tool.return_value = {"ok": True, "data": {"open_prs": rows}}
        facts = h.pre_turn(routine=r, routine_id="r", ctx=ctx)
        out = h.post_turn(
            routine=r,
            routine_id="r",
            facts=facts,
            outcome_text="<routine_outcome>{}</routine_outcome>",
        )
        assert out.ok
        r = RoutinePayloadV1.model_validate_json(out.updated_routine.model_dump_json())
        print(
            len(rows),
            facts.newly_opened_prs,
            facts.closed_since_last_check,
            r.cursor.seen_pr_numbers,
        )


def comment_pages():
    print("#1264 requested page size, page, success, count, final ID")

    class Local(GithubRestProvider):
        def _request_json(self, *, ctx, path, query):
            page = int(query.get("page", 1))
            size = min(int(query["per_page"]), 100)
            if "/pulls/" in path:
                return []
            print("requested", query["per_page"], "page", page)
            start = (page - 1) * size
            return [{"id": n, "body": str(n)} for n in range(1, 151)][
                start : start + size
            ]

    for limit in (99, 100, 101, 150, 200):
        args = GithubFetchCommentsArgs(owner="demo", repo="test", number=7, limit=limit)
        result = Local().fetch_comments(args=args.model_dump(), ctx=None)
        rows = result["data"]["comments"]
        print(result["ok"], len(rows), rows[-1]["id"])


def partial_listing():
    print("#1265 source size, inferred closures, oldest open PR")

    class Local(GithubRestProvider):
        def _request_json(self, *, ctx, path, query):
            assert query["state"] == "open"
            size, page = int(query["per_page"]), int(query.get("page", 1))
            print("request", size, page)
            return self.rows[(page - 1) * size : page * size]

        def invoke_tool(self, *, name, args):
            if self.limit:
                args = dict(args, limit=self.limit)
            return self.list_prs(args=GithubListPrsArgs(**args).model_dump(), ctx=None)

    ctx, h = Local(), GitHubPrReviewHandler()
    r = RoutinePayloadV1(config={"owner": "demo", "repo": "test"})
    for count, limit in [(20, None), (21, None), (21, 100)]:
        ctx.limit = limit
        ctx.rows = [
            {"number": n, "state": "open", "head": {"sha": f"{n:040x}"}}
            for n in range(count, 0, -1)
        ]
        f = h.pre_turn(routine=r, routine_id="r", ctx=ctx)
        print(
            count,
            "closed",
            f.closed_since_last_check,
            "open in source",
            ctx.rows[-1]["number"],
        )
        if count == 21:
            continue
        out = h.post_turn(
            routine=r,
            routine_id="r",
            facts=f,
            outcome_text="<routine_outcome>{}</routine_outcome>",
        )
        assert out.ok
        r = out.updated_routine


SHA = "a" * 40


def post(payload):
    r = RoutinePayloadV1(config={"owner": "demo", "repo": "test"})
    h = GitHubPrReviewHandler()

    facts = build_pr_facts_payload(
        routine_id="r",
        repo="demo/test",
        cursor=r.cursor,
        open_prs_raw=[{"number": 7, "head_sha": SHA}],
    )

    return h.post_turn(
        routine=r,
        routine_id="r",
        facts=facts,
        outcome_text=f"<routine_outcome>{json.dumps(payload)}</routine_outcome>",
    )


def duplicate_findings():
    print("#1266 groups, new count, rendered count, stored hashes, unique hashes")
    for groups in ([["A"]], [["A", "B"]], [["A", "A"]], [["A"], ["B"]], [["A"], ["A"]]):
        rows = [
            {
                "number": 7,
                "head_sha_reviewed": SHA,
                "findings": [
                    {"message": msg, "file": "x.py", "line": 3} for msg in group
                ],
            }
            for group in groups
        ]
        out = post({"reviewed_prs": rows})
        assert out.ok
        hashes = out.updated_routine.cursor.delivered_findings_hashes["7"]
        print(
            groups,
            out.metadata["new_findings_count"],
            out.artifact_body.count("- [info]"),
            len(hashes),
            len(set(hashes)),
        )


def unknown_pr():
    print("#1267 outcome, PR, dropped count, condition, present in artifact")
    for key, n in (
        ("reviewed_prs", 99),
        ("skipped_prs", 99),
        ("skipped_prs", 7),
        ("reviewed_prs", 7),
    ):
        row = (
            {"number": n, "head_sha_reviewed": SHA, "summary": "review"}
            if key == "reviewed_prs"
            else {"number": n, "reason": "defer"}
        )
        out = post({key: [row]})
        print(
            key,
            n,
            out.metadata["dropped_count"],
            out.condition_value,
            f"#{n}" in (out.artifact_body or ""),
        )


if __name__ == "__main__":
    state_filter()
    failed_read()
    repeat_poll()
    comment_pages()
    partial_listing()
    duplicate_findings()
    unknown_pr()
