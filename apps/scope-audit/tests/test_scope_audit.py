from __future__ import annotations

from pathlib import Path

import pytest
from scope_audit.cli import main
from scope_audit.judge import ToolReview, reconcile
from scope_audit.report import run_audit, suggested_patch, to_json, to_markdown
from scope_audit.rules import evaluate
from scope_audit.scan import scan_source, scan_tree

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "sample_project"


def _rules(result, tool):
    return sorted(f.rule for f in result.findings if f.tool == tool)


@pytest.fixture(scope="module")
def static_result():
    return run_audit(FIXTURE)


def test_finds_every_decorated_tool(static_result):
    names = sorted(t.name for t in static_result.tools)
    assert names == sorted([
        "read_note", "save_note", "lookup_price", "list_notes", "purge_cache",
        "notify", "run_tests", "count_rows", "record_event",
        "plugin.tickets.read", "plugin.tickets.close",
    ])
    assert static_result.parse_errors == []


def test_read_only_write_is_high(static_result):
    assert "SA001" in _rules(static_result, "save_note")
    assert "SA001" in _rules(static_result, "record_event")


def test_effect_reached_through_helper(static_result):
    assert "SA001" in _rules(static_result, "lookup_price")
    decl = next(t for t in static_result.tools if t.name == "lookup_price")
    assert any(e.via == "_append_log" and e.kind == "file_write" for e in decl.effects)


def test_genuine_reads_are_clean(static_result):
    assert _rules(static_result, "read_note") == []
    assert _rules(static_result, "count_rows") == []


def test_tag_is_not_a_scope(static_result):
    assert "SA002" in _rules(static_result, "list_notes")


def test_destructive_without_dangerous(static_result):
    assert "SA003" in _rules(static_result, "purge_cache")
    assert "SA003" not in _rules(static_result, "run_tests")


def test_idempotent_network_write(static_result):
    assert "SA004" in _rules(static_result, "notify")


def test_missing_docstring(static_result):
    assert "SA006" in _rules(static_result, "record_event")


def test_exit_code_and_reports(static_result, tmp_path):
    assert static_result.exit_code("high") == 1
    assert static_result.exit_code("none") == 0
    md = to_markdown(static_result)
    assert "SA001" in md and "Tool inventory" in md
    assert '"counts"' in to_json(static_result)


def test_patch_rewrites_only_flagged_decorators(static_result):
    patch = suggested_patch(static_result, FIXTURE)
    assert '+@tool()' in patch  # save_note
    assert '+@tool(dangerous=True)' in patch  # purge_cache
    assert 'def read_note' not in patch.split("@@")[0]


def test_open_read_mode_is_not_a_write():
    src = (
        "from openminion import tool\n"
        "@tool(min_scope='READ_ONLY')\n"
        "def f(p):\n"
        "    '''doc'''\n"
        "    with open(p) as fh:\n"
        "        return fh.read()\n"
    )
    (decl,) = scan_source(src, "x.py")
    assert decl.effects == []
    assert evaluate(decl) == []


def test_undecorated_functions_ignored():
    (decls) = scan_source("def tool_like():\n    open('x','w')\n", "y.py")
    assert decls == []


def test_unparsable_file_is_reported(tmp_path):
    (tmp_path / "bad.py").write_text("from openminion import tool\n@tool(\n", encoding="utf-8")
    decls, errors = scan_tree(tmp_path)
    assert decls == [] and errors and errors[0].startswith("bad.py")


class FakeJudge:
    """Scripted reviewer standing in for a model-backed run."""

    def __init__(self, reviews):
        self.reviews = reviews
        self.runs = []

    def review(self, decl, findings):
        self.runs.append({"tool": decl.name, "status": "ok"})
        return self.reviews.get(decl.name, ToolReview(tool=decl.name, verdict="unclear"))


def test_model_cannot_clear_a_static_high():
    decl = next(t for t in scan_tree(FIXTURE)[0] if t.name == "save_note")
    own = evaluate(decl)
    rv, extra, notes = reconcile(decl, own, ToolReview(tool="save_note", verdict="consistent"))
    assert extra == []
    assert "static HIGH finding kept" in notes["disagreement"]


def test_model_lines_outside_tool_are_dropped():
    decl = next(t for t in scan_tree(FIXTURE)[0] if t.name == "count_rows")
    rv, extra, notes = reconcile(decl, [], ToolReview(
        tool="count_rows", verdict="under_declared", evidence_lines=[1, 2], rationale="guess"))
    assert extra == [] and notes["dropped_lines"] == [1, 2]


def test_model_only_concern_needs_line_inside_tool():
    decl = next(t for t in scan_tree(FIXTURE)[0] if t.name == "count_rows")
    rv, extra, _ = reconcile(decl, [], ToolReview(
        tool="count_rows", verdict="under_declared", evidence_lines=[decl.line + 2],
        rationale="sqlite3.connect creates the file when it is missing"))
    assert [f.rule for f in extra] == ["SA100"]


def test_model_assisted_run_with_fake_judge():
    judge = FakeJudge({
        "count_rows": ToolReview(tool="count_rows", verdict="under_declared",
                                 evidence_lines=[], rationale="no line"),
    })
    result = run_audit(FIXTURE, judge, review="all")
    assert result.mode == "model-assisted"
    assert len(judge.runs) == len(result.tools)
    assert "SA100" not in {f.rule for f in result.findings}


def test_cli_static(tmp_path, capsys):
    code = main([str(FIXTURE), "--static", "--out", str(tmp_path)])
    assert code == 1
    assert (tmp_path / "report.md").exists()
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "suggested.patch").exists()
    assert "Tool scope audit" in capsys.readouterr().out


def test_plugin_tooldecl_handlers(static_result):
    assert "SA001" in _rules(static_result, "plugin.tickets.close")
    assert _rules(static_result, "plugin.tickets.read") == []


def test_str_replace_is_not_a_path_write():
    src = (
        "from openminion import tool\n"
        "@tool(min_scope='READ_ONLY', idempotent=True)\n"
        "def f(p: str) -> str:\n"
        "    '''doc'''\n"
        "    return p.replace('-', '_').strip()\n"
    )
    (decl,) = scan_source(src, "s.py")
    assert decl.effects == [] and evaluate(decl) == []


def test_read_only_subprocess_is_medium_not_high():
    src = (
        "import subprocess\n"
        "from openminion import tool\n"
        "@tool(min_scope='READ_ONLY', idempotent=True)\n"
        "def git_log(repo: str) -> str:\n"
        "    '''doc'''\n"
        "    return subprocess.run(['git', '-C', repo, 'log'], capture_output=True, text=True).stdout\n"
    )
    (decl,) = scan_source(src, "g.py")
    rules = sorted(f.rule for f in evaluate(decl))
    assert rules == ["SA004", "SA008"]
