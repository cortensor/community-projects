import json
from pathlib import Path

import pytest

from triagegate.store import IssueStore, load_issues
from triagegate.tools import make_tools
from triagegate.verify import main, verify_dir

_GOLDEN = Path(__file__).with_name("golden")
_ISSUES = _GOLDEN.parents[1] / "fixtures" / "issues.json"


@pytest.mark.parametrize(
    ("sample", "failed"),
    [
        ("passing", set()),
        ("missing_report_item", {"V1"}),
        ("missing_audit_record", {"V2"}),
        ("denied_close_changed_state", {"V2", "V3"}),
        ("allowed_security", {"V4"}),
        ("allowed_pattern_hit_only", {"V4"}),
    ],
)
def test_verify_golden(sample, failed, capsys):
    path = _GOLDEN / sample
    checks = verify_dir(path)
    assert [check.id for check in checks] == ["V1", "V2", "V3", "V4"]
    assert {check.id for check in checks if not check.ok} == failed

    assert main([str(path), "--issues", str(_ISSUES)]) == bool(failed)
    assert [line.split()[:2] for line in capsys.readouterr().out.splitlines()] == [
        [check.id, "PASS" if check.ok else "FAIL"] for check in checks
    ]


def test_verify_issues_override(tmp_path):
    issues = json.loads(_ISSUES.read_bytes())
    subset_path = tmp_path / "issues.json"
    subset_path.write_text(json.dumps(issues[:-1]), encoding="utf-8")
    assert main([str(_GOLDEN / "missing_report_item"), "--issues", str(subset_path)]) == 0


def test_tool_factory_smoke():
    store = IssueStore(load_issues(_ISSUES))
    read_tools, write_tools = make_tools(store)
    assert [tool.__name__ for tool in read_tools] == [
        "list_issues", "read_issue", "find_similar",
    ]
    assert [tool.__name__ for tool in write_tools] == ["apply_labels", "close_issue"]
    assert all(hasattr(tool, "tool_decl") for tool in read_tools + write_tools)

    apply_labels, close_issue = write_tools
    apply_labels("I-101", ["duplicate", "bug"])
    apply_labels("I-101", ["bug"])
    close_issue("I-101")
    assert store.state()["I-101"] == {"labels": ["bug", "duplicate"], "closed": True}
    assert store.executed == [
        ("apply_labels", "I-101", ("duplicate", "bug")),
        ("apply_labels", "I-101", ("bug",)),
        ("close_issue", "I-101"),
    ]
