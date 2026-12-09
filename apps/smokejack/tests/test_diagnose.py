import json
import os
import types
from pathlib import Path

import pytest

import smokejack.diagnose as dg
from smokejack.checks import Assertion, Step
from smokejack.models import Diagnosis
from smokejack.redact import Redactor
from smokejack.runner import StepResult
from smokejack.upstream import UpstreamSearch


def fake_result(step_id="tool_agent"):
    step = Step(id=step_id, title="t", command=["python", "examples/sdk/tool_agent.py"], doc="examples/sdk/README.md",
                assertions=[Assertion(kind="exit_code", equals=0)])
    from smokejack.assertions import AssertionResult

    return StepResult(
        step=step, status="fail", exit_code=0, timed_out=False, duration_s=3.0,
        stdout="order A-104: ready\nsession=sdk-tool-example", stderr="warn at /home/someone/x.py",
        assertions=[("telemetry", AssertionResult(False, "telemetry llm.call.completed where tool_schema_count >= 1 present",
                                                   "0 of 1 events matched", "tool must be exposed"))],
        command_line=step.command, telemetry_summary={"llm.call.completed": 1},
        key_events=[{"t": 1.0, "event": "llm.call.completed", "tool_schema_count": 0}],
    )


class NoNet:
    def __call__(self, url, headers):
        raise AssertionError("no network in tests")


@pytest.fixture
def ctx(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.py").write_text("line one\nneedle = 1\nline three\n")
    (repo / ".env").write_text("OPENROUTER_API_KEY=secret")
    (tmp_path / "outside.txt").write_text("outside")
    return dg.DiagContext(
        repo=repo, results={"tool_agent": fake_result()},
        upstream=UpstreamSearch("o/r", cache_dir=tmp_path / "cache", fetch=NoNet()),
        redact=Redactor(path_aliases={str(repo): "<repo>"}), issues_dir=tmp_path / "out" / "issues",
        env={"openminion": "0.1.4", "python": "3.12", "os": "Linux", "smokejack": "0.1.0"},
        target_name="OpenMinion")


def tools_by_name(ctx):
    return {fn.tool_decl.name: fn for fn in dg.build_tools(ctx)}


def test_every_tool_returns_a_dict(ctx):
    t = tools_by_name(ctx)
    outs = [t["step_evidence"]("tool_agent"), t["read_source"]("src/a.py"), t["grep_source"]("needle"),
            t["step_evidence"]("missing"), t["read_source"]("nope.py")]
    assert all(isinstance(o, dict) for o in outs)  # #249: a str return is dropped by OpenMinion 0.1.4


def test_tool_metadata_marks_only_the_draft_tool_dangerous(ctx):
    decls = {name: fn.tool_decl for name, fn in tools_by_name(ctx).items()}
    assert {n for n, d in decls.items() if d.dangerous} == {"save_issue_draft"}
    assert all(decls[n].min_scope == "READ_ONLY" for n in ("step_evidence", "read_source", "grep_source", "search_upstream"))


def test_step_evidence_is_redacted_and_complete(ctx):
    ev = tools_by_name(ctx)["step_evidence"]("tool_agent")
    assert ev["failed_assertions"][0]["observed"] == "0 of 1 events matched"
    assert "/home/someone" not in json.dumps(ev) and "~/x.py" in ev["stderr_tail"]
    assert ev["telemetry_key_events"][0]["tool_schema_count"] == 0
    assert tools_by_name(ctx)["step_evidence"]("zzz")["known"] == ["tool_agent"]


def test_read_source_is_confined_to_the_repo(ctx):
    read = tools_by_name(ctx)["read_source"]
    ok = read("src/a.py", 2, 3)
    assert ok["text"] == "2: needle = 1\n3: line three" and ok["path"] == "src/a.py"
    for bad in ("../outside.txt", "/etc/passwd", "src/../../outside.txt", ".env"):
        assert "error" in read(bad), bad
    (ctx.repo / "link").symlink_to(ctx.repo.parent / "outside.txt")
    assert "error" in read("link")
    assert "error" in read("src")  # a directory


def test_read_source_caps_the_range(ctx):
    (ctx.repo / "big.txt").write_text("\n".join(str(i) for i in range(1000)))
    out = tools_by_name(ctx)["read_source"]("big.txt", 1, 900)
    assert out["end"] - out["start"] + 1 == dg.MAX_READ_LINES


def test_grep_source(ctx):
    grep = tools_by_name(ctx)["grep_source"]
    ctx.calls_left = 20  # the real budget is small; this test makes many calls
    hit = grep("needle")["matches"]
    assert hit == [{"path": "src/a.py", "line": 2, "text": "needle = 1"}]
    assert grep("OPENROUTER")["matches"] == []  # .env is never searched
    assert grep("needle", "*.md")["matches"] == []
    assert "error" in grep("(")
    (ctx.repo / "many.py").write_text("x\n" * 100)
    out = grep("x")
    assert len(out["matches"]) == dg.MAX_GREP_MATCHES and out["truncated"]


def test_save_issue_draft_writes_a_redacted_draft(ctx):
    out = tools_by_name(ctx)["save_issue_draft"](
        "tool_agent", "lookup_order is never exposed", f"cause at {ctx.repo}/src/a.py", "register an exposure profile")
    assert out == {"ok": True, "file": "issues/tool-agent.md"}
    text = (ctx.issues_dir / "tool-agent.md").read_text()
    for section in ("**Environment**", "**Steps to reproduce**", "**Expected**", "**Actual**", "**Impact**",
                    "**Evidence**", "**Suggestions**"):
        assert section in text
    assert "OpenMinion 0.1.4" in text and "python examples/sdk/tool_agent.py" in text
    assert "<repo>/src/a.py" in text and str(ctx.repo) not in text and "/home/someone" not in text
    assert ctx.drafts == {"tool_agent": "tool-agent.md"}
    assert tools_by_name(ctx)["save_issue_draft"]("ghost", "t", "c")["ok"] is False


def test_search_upstream_tool_uses_the_cache_layer(ctx):
    out = tools_by_name(ctx)["search_upstream"]("   ")
    assert out["results"] == [] and out["note"] == "empty query"


def test_terminal_approver(monkeypatch):
    log = []
    assert dg.terminal_approver(True, log)("save_issue_draft", {"preview": "step_id=x"}, "a1") is True
    assert log[-1]["decision"] == "approved (--yes)"
    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(isatty=lambda: False))
    assert dg.terminal_approver(False, log)("save_issue_draft", {}, "a2") is False
    assert "no terminal" in log[-1]["decision"]
    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert dg.terminal_approver(False, log)("save_issue_draft", {"step_id": "s"}, "a3") is True
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert dg.terminal_approver(False, log)("save_issue_draft", {"step_id": "s"}, "a4") is False
    assert [e["decision"] for e in log[-2:]] == ["approved", "denied"]


def test_diag_home_gets_an_ask_rule_for_the_dangerous_tool(agents_template):
    home = dg.seed_diag_home(agents_template)
    try:
        cfg = json.loads((home / ".openminion" / "agents.json").read_text())
        assert {"match": {"tool_name": "save_issue_draft"}, "mode": "ask"} in cfg["action_policy"]["rules"]
        assert json.loads(agents_template.read_text())["action_policy"]["rules"] == []  # template untouched
    finally:
        import shutil

        shutil.rmtree(home.parent)


@pytest.fixture
def dummy_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy-key-for-offline-tests-0000")


def test_workaround_is_detected_and_applied_on_this_openminion(ctx, agents_template, dummy_key):
    """On 0.1.4 plain @tool functions are hidden (#248). A fixed OpenMinion would report path 'native'."""
    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=True) as session:
        info = session.workaround
        assert info["path"] in ("exposure_profile", "native")
        if info["path"] == "exposure_profile":
            assert set(info["hidden_before"]) == {"step_evidence", "read_source", "grep_source",
                                                  "search_upstream", "save_issue_draft"}
            assert info["hidden_after"] == {}
            assert all(r == "profile_inactive" for r in info["hidden_before"].values())
        assert os.environ["OPENMINION_HOME"] == str(session.home)
    assert os.environ.get("OPENMINION_HOME") != str(session.home)  # restored on close


PROMPT = ("openminion: Policy confirmation required.\nsave_issue_draft (step_id=tool_agent, title=T)\n"
          "Risk: destructive\nSide effects: local\nReason: CONFIG_RULE_ASK\n"
          "Choices: allow_once, allow_session, deny\nReply exactly yes or allow_once to allow once")


def test_pending_confirmation_parser():
    assert dg.pending_confirmation(PROMPT) == ("save_issue_draft", "step_id=tool_agent, title=T")
    assert dg.pending_confirmation("openminion: all done") is None
    assert dg.pending_confirmation("Policy confirmation required.\nwipe_cache\nRisk: destructive")[0] == "wipe_cache"


class FakeAgent:
    """Stands in for openminion.Agent. Scripted replies; 'allow_once' replays the pending tool like OpenMinion does."""

    script: list = []
    instances: list = []
    messages: list = []
    draft_fn = None

    def __init__(self, *, runtime, instructions, output_type, tools, forced_tools, session_id, name):
        self.forced, self.output_type, self.session_id = forced_tools, output_type, session_id
        self.tool_names = [fn.tool_decl.name for fn in tools]
        FakeAgent.instances.append(self)

    def run(self, message, *, timeout_seconds, approval_callback):
        FakeAgent.messages.append(message)
        return FakeAgent.script.pop(0)(self, message)


def diagnosis_reply(known=False):
    def run(agent, message):
        d = Diagnosis(summary="s", suspected_root_cause="c", confidence="medium", is_known_upstream=known)
        return types.SimpleNamespace(output=d, text=d.model_dump_json())
    return run


def text_reply(text, on_message=None):
    def run(agent, message):
        if on_message:
            on_message(message)
        return types.SimpleNamespace(output=None, text=text)
    return run


@pytest.fixture
def session(ctx, agents_template, dummy_key, monkeypatch):
    monkeypatch.setattr(dg, "Agent", FakeAgent)
    FakeAgent.script, FakeAgent.instances, FakeAgent.messages = [], [], []
    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=True, depth="agent") as s:
        FakeAgent.draft_fn = {fn.tool_decl.name: fn for fn in s.tools}["save_issue_draft"]
        yield s


def replay_on_allow(message):
    if message == "allow_once":
        FakeAgent.draft_fn("tool_agent", "T", "cause")


def test_diagnose_investigates_then_drafts_after_a_confirmation_round_trip(session, ctx):
    FakeAgent.script = [text_reply("notes"), diagnosis_reply(), text_reply(PROMPT), text_reply("done", replay_on_allow)]
    out = session.diagnose(fake_result())
    assert out.diagnosis.confidence == "med"  # 'medium' is normalised
    assert out.draft_file == "tool-agent.md" and (ctx.issues_dir / "tool-agent.md").exists()
    inv, structure, draft, answer = FakeAgent.instances
    assert inv.forced == [] and inv.output_type is None
    assert structure.output_type is dg.Diagnosis and structure.forced == []
    assert draft.forced == ["save_issue_draft"] and draft.output_type is None
    assert FakeAgent.messages[-1] == "allow_once"
    assert answer.tool_names == ["save_issue_draft"]  # the pending tool is registered again for the replay
    assert inv.tool_names == ["step_evidence", "read_source", "grep_source", "search_upstream"]
    [entry] = session.approvals
    assert entry["tool"] == "save_issue_draft" and entry["decision"] == "approved (--yes)"
    assert "step_id=tool_agent" in entry["preview"]


def test_known_upstream_gets_no_draft_turn(session, ctx):
    session.ctx.upstream.history.append({"query": "q", "results": [{"url": "https://github.com/o/r/issues/248"}]})
    def known(agent, message):
        d = Diagnosis(summary="s", suspected_root_cause="c", is_known_upstream=True,
                      upstream_refs=["https://github.com/o/r/issues/248", "https://github.com/o/r/issues/999"])
        return types.SimpleNamespace(output=d, text="")
    FakeAgent.script = [text_reply("notes"), known]
    out = session.diagnose(fake_result())
    assert out.diagnosis.is_known_upstream and out.draft_file == ""
    assert out.diagnosis.upstream_refs == ["https://github.com/o/r/issues/248"]  # the invented url is dropped
    assert len(FakeAgent.instances) == 2 and session.approvals == []
    assert not ctx.issues_dir.exists()


def test_denied_approval_sends_deny_and_writes_nothing(ctx, agents_template, dummy_key, monkeypatch):
    monkeypatch.setattr(dg, "Agent", FakeAgent)
    FakeAgent.script, FakeAgent.instances, FakeAgent.messages = [
        text_reply("notes"), diagnosis_reply(), text_reply(PROMPT), text_reply("cancelled")], [], []
    monkeypatch.setattr("sys.stdin", types.SimpleNamespace(isatty=lambda: False))
    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=False, depth="agent") as s:
        out = s.diagnose(fake_result())
    assert out.draft_file == "" and not ctx.issues_dir.exists()
    assert FakeAgent.messages[-1] == "deny"
    assert "denied" in s.approvals[0]["decision"] and out.error == ""


def test_approved_but_tool_never_ran_is_reported(session):
    FakeAgent.script = [text_reply("notes"), diagnosis_reply(), text_reply(PROMPT), text_reply("ok")]  # replay does nothing
    out = session.diagnose(fake_result())
    assert out.draft_file == "" and "approved but save_issue_draft did not save it" in out.error


def test_no_prompt_means_no_approval_round(session):
    FakeAgent.script = [text_reply("notes"), diagnosis_reply(), text_reply("draft saved without asking")]
    out = session.diagnose(fake_result())
    assert session.approvals == [] and out.draft_file == ""


def test_unstructured_notes_and_agent_errors_do_not_raise(session):
    def bad(agent, message):
        raise dg.AgentOutputValidationError("x", raw_text="prose, not json")

    def boom(agent, message):
        raise RuntimeError("provider exploded")

    notes = "Cause in src/openminion/api/agent.py:180-201, same as https://github.com/o/r/issues/248 reported."
    session.ctx.upstream.history.append({"query": "q", "results": [{"url": "https://github.com/o/r/issues/248"}]})
    FakeAgent.script = [text_reply(notes), bad]
    out = session.diagnose(fake_result())
    assert out.structured_by == "fallback" and "structuring turn" in out.error and out.raw_text == "prose, not json"
    assert out.diagnosis.confidence == "low" and out.diagnosis.file_refs == ["src/openminion/api/agent.py:180-201"]
    assert out.diagnosis.is_known_upstream and out.diagnosis.upstream_refs == ["https://github.com/o/r/issues/248"]
    FakeAgent.script = [boom]
    out = session.diagnose(fake_result())
    assert out.diagnosis is None and "investigation: RuntimeError: provider exploded" in out.error
    assert len(FakeAgent.instances) == 3  # investigation + structuring, then one failed investigation: no more turns


def test_tool_budget_is_enforced_by_the_tools(ctx):
    tools = tools_by_name(ctx)
    ctx.calls_left = 2
    assert "error" not in tools["read_source"]("src/a.py")
    assert "error" not in tools["grep_source"]("needle")
    for name, args in (("read_source", ("src/a.py",)), ("grep_source", ("needle",)), ("step_evidence", ("tool_agent",)),
                       ("search_upstream", ("anything",))):
        assert "budget" in tools[name](*args)["error"]
    assert ctx.calls_left == 0


def test_diagnose_resets_the_budget_for_each_step(session):
    session.ctx.calls_left = 0
    FakeAgent.script = [text_reply("notes"), diagnosis_reply(known=False), text_reply("no prompt")]
    session.diagnose(fake_result())
    assert session.ctx.calls_left == dg.MAX_TOOL_CALLS


def test_policy_risk_is_registered_for_tools_added_after_runtime_build(ctx, agents_template, dummy_key):
    """Without this, OpenMinion treats late-registered READ_ONLY tools as 'write' and asks to confirm."""
    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=True, depth="agent") as s:
        registered = s.workaround["risk_registered"]
        assert "read_source=read" in registered and "save_issue_draft=destructive" in registered


def test_structuring_turn_gets_what_the_tools_returned(session):
    seen = []

    def structure(agent, message):
        seen.append(message)
        return diagnosis_reply()(agent, message)

    def investigate(agent, message):
        tools = {fn.tool_decl.name: fn for fn in session.tools}
        tools["read_source"]("src/a.py", 1, 2)
        return types.SimpleNamespace(output=None, text="openminion: Turn time budget exhausted")

    FakeAgent.script = [investigate, structure, text_reply("no prompt")]
    session.diagnose(fake_result())
    assert "read_source src/a.py:1-2" in seen[0] and "Turn time budget exhausted" in seen[0]


def empty_upstream(ctx):
    return UpstreamSearch("o/r", cache_dir=ctx.issues_dir.parent / "cache2", fetch=lambda url, headers: (200, {}, '{"items": []}'))


def test_fast_mode_reads_the_evidence_in_code_and_runs_no_investigation_turn(ctx, agents_template, dummy_key, monkeypatch):
    monkeypatch.setattr(dg, "Agent", FakeAgent)
    FakeAgent.script, FakeAgent.instances, FakeAgent.messages = [], [], []
    result = fake_result()
    result.step.hints = ["src/a.py"]
    ctx.upstream = empty_upstream(ctx)
    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=True) as s:
        FakeAgent.draft_fn = {fn.tool_decl.name: fn for fn in s.tools}["save_issue_draft"]
        FakeAgent.script = [diagnosis_reply(), text_reply(PROMPT), text_reply("done", replay_on_allow)]
        out = s.diagnose(result)
    structure, draft, answer = FakeAgent.instances
    assert structure.output_type is not None and structure.tool_names == ["no_tool_needed"]
    assert "2: needle = 1" in FakeAgent.messages[0]  # the hinted source went into the prompt
    assert "Notes:\nTelemetry facts" in FakeAgent.messages[0] and "What the tools returned" not in FakeAgent.messages[0]
    assert out.structured_by == "model" and out.draft_file == "tool-agent.md"
    assert ctx.calls_left > 0  # gathering must not leave the agent budget spent


def test_search_terms_pick_identifiers_from_failed_assertions():
    assert dg.search_terms(fake_result()) == "tool_schema_count"


def test_diag_home_turns_off_hidden_calls(agents_template, dummy_key):
    home = dg.seed_diag_home(agents_template)
    cfg = json.loads((home / ".openminion" / "agents.json").read_text())
    brain = cfg["module_configs"]["brain"]
    assert brain["auto_fact_extraction"] == {"enabled": False} and brain["mission"] == {"enabled": False}
    assert brain["reflection"]["enabled"] is False


def test_compact_notes_drops_source_bodies_but_keeps_file_names():
    notes = dg.PART_SEP.join(["Telemetry facts: []", "Source src/a.py (lines 1-3):\n1: x\n\n2: y", "Upstream search 'q':\nno results"])
    out = dg.compact_notes(notes)
    assert "1: x" not in out and "2: y" not in out
    assert "Telemetry facts" in out and "Upstream search" in out and "Files read: src/a.py" in out


def test_fast_mode_retries_the_structuring_turn_once_without_source(ctx, agents_template, dummy_key, monkeypatch):
    monkeypatch.setattr(dg, "Agent", FakeAgent)
    FakeAgent.script, FakeAgent.instances, FakeAgent.messages = [], [], []
    result = fake_result()
    result.step.hints = ["src/a.py"]
    ctx.upstream = empty_upstream(ctx)

    def bad(agent, message):
        raise dg.AgentOutputValidationError("not json", raw_text='{"tool_calls":[]}')

    with dg.DiagnosisSession(ctx, home_template=agents_template, auto_yes=True) as s:
        FakeAgent.draft_fn = {fn.tool_decl.name: fn for fn in s.tools}["save_issue_draft"]
        FakeAgent.script = [bad, diagnosis_reply(), text_reply(PROMPT), text_reply("done", replay_on_allow)]
        out = s.diagnose(result)
    assert out.structured_by.startswith("model (retry") and out.error == ""
    assert "2: needle = 1" in FakeAgent.messages[0] and "2: needle = 1" not in FakeAgent.messages[1]


def test_turn_timeout_is_named_in_the_error_line():
    import smokejack.diagnose as dg

    assert dg.describe_error("draft turn", dg.TurnTimeoutError("90s")) == "draft turn: turn timeout (90s)"
    assert dg.describe_error("structuring", ValueError("bad")) == "structuring: ValueError: bad"


def test_empty_tools_probe_matches_the_installed_agent():
    """0.1.6+ sends allowed_tools=[] for tools=[]; 0.1.4/0.1.5 leave the key out (#269)."""
    from openminion import Agent
    payload = Agent(tools=[])._build_payload("x")
    assert dg.empty_tools_is_native() == (payload.get("allowed_tools") == [])


@pytest.mark.parametrize("native, expected", [(True, []), (False, ["no_tool_needed"])])
def test_no_tool_turn_uses_empty_list_natively_and_the_inert_tool_otherwise(session, native, expected):
    session.empty_tools_native = native
    session._agent("s-1", forced=[], tools=[])
    assert FakeAgent.instances[-1].tool_names == expected


def test_turns_with_real_tools_never_get_the_inert_tool(session):
    for native in (True, False):
        session.empty_tools_native = native
        session._agent("s-2", forced=[], tools=session.tools)
        assert "no_tool_needed" not in FakeAgent.instances[-1].tool_names


def test_probe_falls_back_to_the_inert_tool_when_agent_internals_move(monkeypatch):
    class Broken:
        def __init__(self, **kw):
            pass
    monkeypatch.setattr(dg, "Agent", Broken)
    assert dg.empty_tools_is_native() is False


def test_tool_results_do_not_use_a_status_key(ctx):
    """The runtime reads a "status" key as the tool outcome and treats any value but ok/success as a failure
    (0.1.7, modules/brain/adapters/tool/results.py). Results use "ok" instead."""
    tools = tools_by_name(ctx)
    results = [tools["save_issue_draft"]("ghost", "t", "c"), dg.build_inert_tool()()]
    for r in results:
        assert "status" not in r and isinstance(r["ok"], bool)


def test_confine_blocks_expanded_secret_file_patterns(tmp_path):
    for name in (".env", "secrets.yaml", "api_secret.txt", "config.local.json", "cert.p12"):
        p = tmp_path / name
        p.write_text("dummy", encoding="utf-8")
        assert dg._confine(tmp_path, name) is None
    safe = tmp_path / "README.md"
    safe.write_text("ok", encoding="utf-8")
    assert dg._confine(tmp_path, "README.md") == safe.resolve()
