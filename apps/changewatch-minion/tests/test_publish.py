"""Deterministic tests for changewatch.publish (gated write side)."""

from __future__ import annotations

from changewatch import publish
from changewatch.publish import (
    fallback_allowed,
    file_matches_markdown,
    publish_session_id,
    stage_output_path,
    stage_report_content,
    write_report,
    write_staged_report,
)


def _reset():
    publish._STAGED.clear()


def test_write_report_writes_staged_content(tmp_path):
    _reset()
    target = tmp_path / "report.md"
    stage_output_path(str(target))
    stage_report_content("# ChangeWatch\n")
    result = write_report()
    assert target.read_text(encoding="utf-8") == "# ChangeWatch\n"
    assert "wrote 14 chars" in result
    assert "sha256=" in result


def test_write_report_missing_path(tmp_path):
    _reset()
    stage_report_content("x")
    assert write_report().startswith("error: no output path staged")


def test_write_report_missing_content(tmp_path):
    _reset()
    stage_output_path(str(tmp_path / "report.md"))
    assert write_report().startswith("error: no report content staged")


def test_write_staged_report_matches_tool_write(tmp_path):
    # The deterministic fallback writes byte-identical content.
    _reset()
    target = tmp_path / "report.md"
    stage_output_path(str(target))
    stage_report_content("# ChangeWatch\n")
    result = write_staged_report()
    assert target.read_text(encoding="utf-8") == "# ChangeWatch\n"
    assert "wrote 14 chars" in result


def test_write_staged_report_missing_content(tmp_path):
    _reset()
    stage_output_path(str(tmp_path / "report.md"))
    assert write_staged_report().startswith("error: no report content staged")


def test_fallback_allowed_only_after_approved_attempt():
    # Deny-only run: never fall back (the gate must hold).
    assert fallback_allowed(published=False, approved_attempted=False) is False
    # Approved attempt failed, nothing written: fall back.
    assert fallback_allowed(published=False, approved_attempted=True) is True
    # Handoff already wrote: no fallback needed.
    assert fallback_allowed(published=True, approved_attempted=True) is False


def test_publish_session_id_is_fresh():
    assert publish_session_id("changewatch-fixture-shop") == (
        "changewatch-fixture-shop-publish"
    )
    assert publish_session_id("changewatch-fixture-shop") != "changewatch-fixture-shop"


def test_file_matches_markdown(tmp_path):
    target = tmp_path / "report.md"
    assert file_matches_markdown(str(target), "# x\n") is False  # missing
    target.write_text("# x\n", encoding="utf-8")
    assert file_matches_markdown(str(target), "# x\n") is True
    # A stale report from an earlier run must not count as published.
    assert file_matches_markdown(str(target), "# y\n") is False
