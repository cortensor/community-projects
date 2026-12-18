import asyncio

import pytest

pytest.importorskip("mcp")

from tallyman import store  # noqa: E402
from tallyman.mcp_server import build_server  # noqa: E402
from tallyman.models import Check, IssueCase, ProbeRun, Verdict  # noqa: E402


def test_mcp_tools_report_recorded_verdicts(tmp_path, monkeypatch):
    monkeypatch.setenv("TALLYMAN_RESULTS", str(tmp_path))
    case = IssueCase(number=857, title="leak", url="u", acceptance_note="n", r_prev="0.1.24", r_fix="0.1.25")
    store.write_json(store.results_dir(857) / "case.json", case)
    run = ProbeRun(version="0.1.25", platform="p", checks=[Check(id="c1", passed=True, bug_specific=True)])
    store.write_json(store.results_dir(857) / "verdict.json", Verdict(issue=857, verdict="ACCEPTED", fix=run,
                                                                     r_prev="0.1.24", r_fix="0.1.25"))
    server = build_server()
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"tallyman_verdict", "tallyman_report", "tallyman_board"}
    out = asyncio.run(server.call_tool("tallyman_verdict", {"issue": 857}))
    assert "ACCEPTED" in str(out)
    missing = asyncio.run(server.call_tool("tallyman_verdict", {"issue": 1}))
    assert "not verified yet" in str(missing)
