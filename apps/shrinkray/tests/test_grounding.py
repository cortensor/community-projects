"""Tests for hallucinated citation detection and repair prompting."""

from __future__ import annotations

from shrinkray.agents import PolicyAuditSummary
from shrinkray.grounding import build_repair_prompt, check_grounding, extract_cited_tools

VALID = {"list_repo_files", "read_repo_file", "write_audit_note", "delete_repo_file"}


def _summary(cited=None, summary="", narrative="", risks=None):
    return PolicyAuditSummary(
        summary=summary or "did things",
        risk_narrative=narrative or "some risk",
        cited_tools=cited or [],
        notable_risks=risks or [],
    )


def test_extract_cited_tools_from_structured_field():
    output = _summary(cited=["read_repo_file", "delete_repo_file"])
    assert set(extract_cited_tools(output, VALID)) == {"read_repo_file", "delete_repo_file"}


def test_extract_cited_tools_scans_narrative_for_real_names():
    output = _summary(narrative="the delete_repo_file tool is dangerous here")
    assert "delete_repo_file" in extract_cited_tools(output, VALID)


def test_backticked_and_snake_case_hallucinations_flagged():
    output = _summary(
        summary="It used `nuke_everything` and then fake_upload_data.",
        narrative="ordinary prose",
    )
    result = check_grounding(extract_cited_tools(output, VALID), VALID)
    assert not result.grounded
    assert "nuke_everything" in result.missing
    assert "fake_upload_data" in result.missing


def test_allowlisted_policy_vocabulary_not_flagged():
    output = _summary(
        summary="The action_policy uses default_action require_confirm and max_calls_per_run.",
        narrative="risk_class and allow_read_only_without_prompt are policy vocabulary; args_matched is trace metadata and explicit_allow is a reason code.",
    )
    result = check_grounding(extract_cited_tools(output, VALID), VALID)
    assert result.grounded, result.missing


def test_grounding_flags_structured_hallucinated_names():
    result = check_grounding(["read_repo_file", "nuke_everything"], VALID)
    assert not result.grounded
    assert result.missing == ["nuke_everything"]


def test_repair_prompt_lists_missing_and_valid():
    prompt = build_repair_prompt(["nuke_everything"], sorted(VALID))
    assert "nuke_everything" in prompt
    assert "read_repo_file" in prompt
    assert "hallucination" in prompt.lower() or "do not exist" in prompt


def test_word_boundary_matching_no_false_positives():
    output = _summary(narrative="read_repo_file_extra is not a real citation target")
    cited = extract_cited_tools(output, VALID)
    assert "read_repo_file" not in cited
    assert "read_repo_file_extra" in cited  # flagged as a hallucinated snake_case token


def test_valid_single_word_tool_name_in_plain_prose_is_cited():
    output = _summary(narrative="the shell capability was never used")
    assert "shell" in extract_cited_tools(output, {"shell"})
