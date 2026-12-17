"""The example agent's tools, called directly (no model)."""

from __future__ import annotations

from pathlib import Path

import httpx

from cortensor_starter.issues import IssueSource
from cortensor_starter.tools import (
    ToolLog,
    build_tools,
    environment_facts,
    load_cortensor_notes,
    match_notes,
    report_body_text,
)

DATA = Path(__file__).resolve().parents[1] / "src" / "cortensor_starter" / "data"


def offline_tools(tmp_path: Path, facts: str = ""):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    source = IssueSource(client, DATA, mode="offline")
    log = ToolLog()
    tools = {t.__name__: t for t in build_tools(source, tmp_path / "drafts", load_cortensor_notes(DATA), log, facts)}
    return tools, log


def test_lookups_are_dated_so_openminion_counts_them_as_live_evidence(tmp_path: Path):
    tools, log = offline_tools(tmp_path)
    found = tools["search_known_issues"]("ValueError: Session 'cli-run' belongs to target 'api-user'")
    assert found["retrieved_at"] and 603 in [issue["number"] for issue in found["issues"]]
    issue = tools["read_issue"](603)
    assert issue["found"] and issue["number"] == 603 and issue["retrieved_at"]
    assert tools["read_issue"](999999)["found"] is False
    assert [call["tool"] for call in log.calls] == ["search_known_issues", "read_issue", "read_issue"]


def test_read_issue_fields_fit_openminions_string_limit(tmp_path: Path):
    tools, _ = offline_tools(tmp_path)
    issue = tools["read_issue"](603)
    # OpenMinion 0.1.26 cuts any string in a tool result at 1,200 characters.
    for key in ("opening", "error_lines", "what_works_or_fails"):
        assert len(issue[key]) <= 1200
    assert "body" not in issue
    assert "belongs to target" in issue["error_lines"]


def test_a_body_decoded_into_a_dict_is_saved_as_sections(tmp_path: Path):
    tools, log = offline_tools(tmp_path)
    # What reached the tool on 2026-12-14 after OpenMinion decoded the model's JSON body (#1087).
    printed_dict = "{'Summary': 'Startup fails.', 'Steps to reproduce': 'Run it.', 'Expected': 'It starts.', 'Actual': 'RuntimeError'}"
    tools["save_report_draft"](title="Startup fails", body=printed_dict)
    text = Path(log.saved_drafts[0]).read_text(encoding="utf-8")
    assert "## Summary\n\nStartup fails." in text and "{'Summary'" not in text
    assert report_body_text('{"Summary": "s", "Actual": ["a", "b"]}') == "## Summary\n\ns\n\n## Actual\n\n- a\n- b"
    assert report_body_text("plain text") == "plain text"
    # A dict with nothing in it is an empty draft, so nothing is written.
    assert tools["save_report_draft"](title="t", body={"Summary": "", "Actual": ""}).startswith("Not saved")
    assert len(log.saved_drafts) == 1


def test_empty_draft_writes_nothing(tmp_path: Path):
    tools, log = offline_tools(tmp_path)
    reply = tools["save_report_draft"]()
    assert reply.startswith("Not saved")
    assert not (tmp_path / "drafts").exists()
    assert log.saved_drafts == []


def test_draft_gets_the_real_environment_not_the_models_guess(tmp_path: Path):
    facts = environment_facts("RuntimeError: boom", "local", "llama3.1:8b")
    tools, log = offline_tools(tmp_path, facts)
    tools["save_report_draft"](title="Boom on start", body="Summary: it fails.")
    text = Path(log.saved_drafts[0]).read_text(encoding="utf-8")
    assert text.startswith("# Boom on start")
    assert "added by Cortensor Starter, not by the model" in text
    assert "RuntimeError: boom" in text and "`llama3.1:8b`" in text


def test_cortensor_notes_match_on_two_words():
    notes = load_cortensor_notes(DATA)
    assert notes
    portal = match_notes(notes, "Portal request timed out after 480 s with router_error")
    assert portal and portal[0]["id"] == "portal-completion"
    # One shared word ("session") is not enough to attach a note.
    assert match_notes(notes, "ValueError: Session 'cli-run' belongs to target 'api-user'") == []
