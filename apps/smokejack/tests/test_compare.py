import json

from smokejack.checks import version_at_least
from smokejack.cli import main
from smokejack.compare import CompareError, compare_reports, load_report, render_markdown

import pytest


def step(sid, status, kind="", refs=()):
    triage = {"kind": kind, "refs": [dict(r) for r in refs], "note": ""} if kind else None
    return {"id": sid, "status": status, "triage": triage}


def report(version, steps):
    return {
        "tool": "smokejack", "generated_at": "2026-10-15T00:00:00Z",
        "environment": {"openminion": version, "provider": "p / m"},
        "summary": {s: sum(1 for x in steps if x["status"] == s) for s in ("pass", "fail", "error")},
        "steps": steps,
    }


OLD = report("0.1.4", [
    step("a", "fail", "known", [{"ref": "#248", "fixed_in": "0.1.5"}]),
    step("b", "pass"),
    step("c", "fail", "known", [{"ref": "#269"}]),
    step("d", "fail", "model-dependent"),
    step("gone", "pass"),
])
NEW = report("0.1.5", [
    step("a", "pass", "fixed", [{"ref": "#248", "fixed_in": "0.1.5"}]),
    step("b", "fail"),
    step("c", "fail", "known", [{"ref": "#269"}]),
    step("d", "fail", "regression", [{"ref": "#260", "fixed_in": "0.1.5"}]),
    step("fresh", "pass"),
])


def test_rows_describe_each_change():
    rows = {r["step"]: r for r in compare_reports(OLD, NEW)}
    assert rows["a"] == {"step": "a", "old": "fail", "new": "pass", "issues": ["#248"], "note": "fixed in 0.1.5"}
    assert rows["b"]["note"] == "regression" and rows["b"]["issues"] == []
    assert rows["c"]["note"] == "still failing, known upstream" and rows["c"]["issues"] == ["#269"]
    assert rows["d"]["note"].startswith("regression")
    assert rows["gone"]["new"] == "-" and "no longer" in rows["gone"]["note"]
    assert rows["fresh"]["old"] == "-" and rows["fresh"]["note"] == "new step"


def test_issue_falls_back_to_the_old_report_when_the_new_one_has_none():
    old = report("0.1.4", [step("x", "fail", "known", [{"ref": "#251"}])])
    new = report("0.1.5", [step("x", "pass")])
    row = compare_reports(old, new)[0]
    assert row["issues"] == ["#251"] and row["note"] == "fixed"


def test_markdown_table_and_summary():
    md = render_markdown(OLD, NEW)
    assert "openminion 0.1.4 to 0.1.5" in md
    assert "| `a` | FAIL | PASS | #248 | fixed in 0.1.5 |" in md
    assert "1 step(s) fixed, 2 regressed" in md


def test_load_report_rejects_other_json(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{}")
    with pytest.raises(CompareError, match="not a Smokejack"):
        load_report(p)
    with pytest.raises(CompareError, match="not found"):
        load_report(tmp_path / "missing.json")
    p.write_text("nope")
    with pytest.raises(CompareError, match="not valid JSON"):
        load_report(p)


def test_cli_compare_prints_and_writes(tmp_path, capsys):
    (tmp_path / "old.json").write_text(json.dumps(OLD))
    (tmp_path / "new.json").write_text(json.dumps(NEW))
    out = tmp_path / "t.md"
    assert main(["compare", str(tmp_path / "old.json"), str(tmp_path / "new.json"), "--out", str(out)]) == 0
    assert "fixed in 0.1.5" in capsys.readouterr().out and out.read_text().startswith("# Smokejack compare")
    assert main(["compare", str(tmp_path / "nope.json"), str(tmp_path / "new.json")]) == 2


def test_version_comparison():
    assert version_at_least("0.1.5", "0.1.5") and version_at_least("0.1.10", "0.1.5")
    assert version_at_least("0.2.0.dev1", "0.1.5")
    assert not version_at_least("0.1.4", "0.1.5") and not version_at_least("not installed", "0.1.5")


def test_fixed_then_failing_for_another_reason_is_said_so():
    old = report("0.1.4", [step("h", "fail", "known", [{"ref": "#257", "fixed_in": "0.1.5"}])])
    new = report("0.1.5", [step("h", "fail", "unexplained")])
    new["steps"][0]["triage"]["fixed"] = [{"ref": "#257", "fixed_in": "0.1.5"}]
    row = compare_reports(old, new)[0]
    assert row["issues"] == ["#257"] and row["note"] == "old problem fixed, now fails for another reason"
