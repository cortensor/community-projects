"""Offline tests: no network, no model."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from pinbump.agent import Finding, Review, Verdict, make_read_tools
from pinbump.releases import Bullet, bullets_between, match_candidates, parse_changelog
from pinbump.scan import scan_project

LEGACY = Path(__file__).resolve().parents[1] / "examples" / "legacy-app"

CHANGELOG = """# Changelog

## Unreleased

- Not dated, must be skipped.

## Current package line - 2026-12-02

- Remove `pyodide` from the sandbox registry. `build_sandbox_adapter("pyodide")`
  now rejects it (Refs #907).

- The ordinary brain tool caller now awaits an async `@tool` handler.

## Current package line - 2026-11-04

- Older entry about `Agent`.
"""


def test_parse_changelog_dates_and_wrapping():
    bullets = parse_changelog(CHANGELOG)
    assert [b.id for b in bullets] == ["2026-12-02#1", "2026-12-02#2", "2026-11-04#1"]
    first = bullets[0]
    assert "now rejects it" in first.text  # continuation line joined
    assert "build_sandbox_adapter" in first.identifiers
    assert first.refs == ("907",)
    assert "remove" in first.risk_words


def test_bullets_between_is_exclusive_of_start():
    bullets = parse_changelog(CHANGELOG)
    got = bullets_between(bullets, dt.date(2026, 11, 4), dt.date(2026, 12, 3))
    assert [b.id for b in got] == ["2026-12-02#1", "2026-12-02#2"]


def test_scan_legacy_app():
    scan = scan_project(LEGACY)
    assert scan.pinned_version == "0.1.18"
    assert scan.pins[0].path == "requirements.txt"
    syms = scan.symbols()
    assert {"build_sandbox_adapter", "subagent", "Agent", "status", "doctor"} <= syms
    assert "runtime" not in syms and "modules" not in syms  # path segments dropped


def test_floor_pins(tmp_path):
    (tmp_path / "requirements.txt").write_text("openminion-extras==9.9\nopenminion>=0.1.11\n")
    scan = scan_project(tmp_path)
    assert [(p.version, p.operator) for p in scan.pins] == [("0.1.11", ">=")]


def test_generic_names_need_backticks():
    bullets = parse_changelog(
        "## Current package line - 2026-12-02\n\n"
        "- The tool name is now shown.\n\n"
        "- Await async `@tool` handlers.\n"
    )
    cands = match_candidates(bullets, {"tool", "name"})
    assert [c.bullet.id for c in cands] == ["2026-12-02#2"]


def test_read_lines_refuses_escape():
    scan = scan_project(LEGACY)
    log: list[str] = []
    _, read_lines = make_read_tools(scan, log)
    fn = getattr(read_lines, "__wrapped__", read_lines)
    assert "refused" in fn("../../pyproject.toml", 1, 5)
    assert "1: " in fn("notes_bot.py", 1, 3)


def test_skeptic_downgrade():
    bullet = Bullet("2026-12-02#1", dt.date(2026, 12, 2), "x")
    cand = match_candidates([bullet], set())  # no match -> empty
    assert cand == []
    from pinbump.releases import Candidate

    f = Finding(Candidate(bullet, ("x",)), Verdict(severity="breaking", reason="r"))
    assert f.severity == "breaking"
    f.reviewed = Review(confirmed=False, reason="usage is dead code")
    assert f.severity == "behavior"


def test_parse_notes():
    from pinbump.agent import parse_notes

    v = parse_notes(
        "I read the code.\n**SEVERITY:** breaking\nAFFECTED: notes_bot.py:15, notes_bot.py:48\n"
        "ACTION: Stop calling build_sandbox_adapter('pyodide').\nREASON: The entry removes pyodide."
    )
    assert v is not None and v.severity == "breaking"
    assert v.affected == ["notes_bot.py:15", "notes_bot.py:48"]
    assert parse_notes("SEVERITY: none\nAFFECTED: -\nACTION: none\nREASON: unrelated").action == ""
    assert parse_notes("The severity is behavior.") is None


def test_positional_call_sites_are_usages():
    scan = scan_project(LEGACY)
    lines = {u.line for u in scan.usages if u.symbol.endswith("build_sandbox_adapter")}
    call_line = next(i for i, l in enumerate((LEGACY / "notes_bot.py").read_text().splitlines(), 1) if 'build_sandbox_adapter("pyodide")' in l)
    assert call_line in lines
