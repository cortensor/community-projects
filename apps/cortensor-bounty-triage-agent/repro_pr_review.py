"""Reproduce ten GitHub review and CI observations locally. No network or credentials."""

import json
from unittest.mock import Mock

from openminion.modules.tool.registry import ToolRegistry
from openminion.services.runtime.routine_context import ToolRegistryPreTurnContext
from openminion.tools.github.rest import GithubRestProvider
from openminion.tools.github.schemas import (
    GithubFetchChecksArgs,
    GithubFetchCommentsArgs,
    GithubListPrsArgs,
)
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
    print("#1262 source, closed PRs, ok, failures after polling")
    r = RoutinePayloadV1(
        config=dict(owner="demo", repo="test"),
        cursor=dict(seen_pr_numbers=[7, 8], consecutive_failures=2),
    )
    h = GitHubPrReviewHandler()
    missing = ToolRegistryPreTurnContext(registry=ToolRegistry())
    print(missing.invoke_tool(name="github.list_prs", args={})["error"]["code"])
    empty = Mock()
    empty.invoke_tool.return_value = {"ok": True, "data": {"open_prs": []}}
    listed = Mock()
    listed.invoke_tool.return_value = {
        "ok": True,
        "data": {"open_prs": [{"number": n, "head_sha": "a" * 40} for n in (7, 8)]},
    }
    for source, ctx in (
        ("no-context", None), ("unavailable", missing), ("empty", empty), ("listed", listed)
    ):
        print(source, end=" ")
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


class Local(GithubRestProvider):
    def _request_json(self, *, ctx, path, query=None):
        if path.endswith("/status"):
            return self.combined
        assert path.endswith("/check-runs")
        size, page = int(query["per_page"]), int(query["page"])
        return {
            "total_count": len(self.runs),
            "check_runs": self.runs[(page - 1) * size : page * size],
        }


def fetch(runs, combined, expected):
    p = Local()
    p.runs, p.combined = runs, combined
    options = {} if expected is None else {"expected_checks": expected}
    args = GithubFetchChecksArgs(
        owner="demo", repo="test", head_sha="a" * 40, **options
    )
    return p.fetch_checks(args=args.model_dump(), ctx=None)["data"]


def truncated_checks():
    print(
        "#1268 total jobs, failure position (0 for none), jobs read, truncated, overall"
    )

    combined = {
        "state": "success",
        "statuses": [{"context": "build", "state": "success"}],
    }
    for count, fail in [(300, 0), (300, 300), (301, 300), (301, 301)]:
        runs = [
            {
                "name": f"job-{i}",
                "status": "completed",
                "conclusion": "failure" if i == fail else "success",
            }
            for i in range(1, count + 1)
        ]
        d = fetch(runs, combined, [])
        print(
            count,
            fail,
            len(d["check_runs"]),
            d["check_runs_truncated"],
            d["overall_result"],
        )


def actions_only():
    print("#1269 legacy status count, expected names, overall, missing")

    runs = [{"name": "test", "status": "completed", "conclusion": "success"}]
    for statuses in ([], [{"context": "build", "state": "pending"}]):
        for expected in (None, [], ["test"], ["test", "docs"]):
            d = fetch(
                runs,
                {
                    "state": "pending",
                    "total_count": len(statuses),
                    "statuses": statuses,
                },
                expected,
            )
            print(
                len(statuses),
                "omitted" if expected is None else expected,
                d["overall_result"],
                d["missing_expected_checks"],
            )


def clean_approval():
    print("#1270 summary, ok, dropped, recorded, actionable next poll")
    for summary in (None, "Clean"):
        row = {"number": 7, "head_sha_reviewed": SHA, "review_state": "approved_lgtm"}
        if summary:
            row["summary"] = summary
        out = post({"reviewed_prs": [row]})
        cursor = out.updated_routine.cursor
        nxt = build_pr_facts_payload(
            routine_id="r",
            repo="demo/test",
            cursor=cursor,
            open_prs_raw=[{"number": 7, "head_sha": SHA}],
        )
        print(
            summary,
            out.ok,
            out.metadata["dropped_count"],
            "7" in cursor.last_review_per_pr,
            [pr.number for pr in nxt.open_prs],
        )


if __name__ == "__main__":
    state_filter()
    failed_read()
    repeat_poll()
    comment_pages()
    partial_listing()
    duplicate_findings()
    unknown_pr()
    truncated_checks()
    actions_only()
    clean_approval()
