import argparse
import json

from fixwatch import cli, matrix, report


def test_works_since_and_regression():
    rel = ["0.1.20", "0.1.24", "0.1.26", "0.1.27"]
    assert report.works_since({"0.1.20": "BUG", "0.1.24": "FIXED", "0.1.26": "ERROR", "0.1.27": "FIXED"}, rel) == ("0.1.24", None)
    assert report.works_since({"0.1.20": "FIXED", "0.1.24": "BUG", "0.1.27": "FIXED"}, rel) == ("0.1.27", "0.1.20 -> 0.1.24")
    assert report.works_since({"0.1.24": "FIXED", "0.1.27": "BUG"}, rel) == (None, "0.1.24 -> 0.1.27")
    assert report.works_since({"0.1.27": "ERROR"}, rel) == (None, None)
    # err on the newest is not "works"; releases the probe never ran on are not passes
    assert report.works_since({"0.1.20": "FIXED", "0.1.24": "ERROR", "0.1.26": "FIXED", "0.1.27": "ERROR"}, rel) == (None, None)
    assert report.works_since({"0.1.20": "FIXED", "0.1.27": "FIXED"}, rel) == ("0.1.27", None)


def _rec(tmp_path, probe, outcome, line="FIXED: ok"):
    script = tmp_path / "probes" / f"{probe}.py"
    script.write_text(f"# {probe}\n")
    runs = {v: [{"rc": 3, "stdout_tail": "x not in this version"}] if o == "ERROR" else
            [{"rc": 0 if o == "FIXED" else 1, "stdout_tail": line if o == "FIXED" else "BUG: broken thing"}]
            for v, o in outcome.items()}
    rec = {"issue": probe, "check_sha": matrix.check_sha(script), "outcome": outcome, "runs": runs}
    (tmp_path / "results" / "blocks" / f"{probe}.json").write_text(json.dumps(rec))


def test_blocks_report(tmp_path, monkeypatch):
    (tmp_path / "probes").mkdir()
    (tmp_path / "results" / "blocks").mkdir(parents=True)
    monkeypatch.setattr(report, "ROOT", tmp_path)
    _rec(tmp_path, "tools__a", {"0.1.20": "ERROR", "0.1.24": "BUG", "0.1.27": "FIXED", "dev": "FIXED"}, "FIXED: a works")
    _rec(tmp_path, "tools__b", {"0.1.20": "FIXED", "0.1.24": "FIXED", "0.1.27": "FIXED"})
    _rec(tmp_path, "models__c", {"0.1.20": "FIXED", "0.1.24": "FIXED", "0.1.27": "BUG"})
    out = report.blocks_report()
    assert "| models | 1 | 0/1 | not yet (fails on newest) | models__c (0.1.24 -> 0.1.27) |" in out
    assert "| tools | 2 | 2/2 | 0.1.27 | none |" in out  # tools__a only works from 0.1.27
    assert "| `tools__a` | yes | 0.1.27 |  | n/a | FAIL | PASS | PASS |" in out
    assert "| `tools__a` | PASS: a works |" in out and "| `models__c` | FAIL: broken thing |" in out
    assert "FIXED" not in out.split("## Per block")[1] and "BUG" not in out.split("## Per block")[1]
    (tmp_path / "probes" / "tools__b.py").write_text("changed\n")  # changed probe: its stale result is dropped
    assert "`tools__b`" not in report.blocks_report()


def test_matrix_blocks_runs_probe_ids(tmp_path, monkeypatch):
    (tmp_path / "tools__x.py").write_text("")
    (tmp_path / "agent__y.py").write_text("")
    monkeypatch.setitem(cli.SOURCES, "blocks", tmp_path)
    calls = []
    monkeypatch.setattr(matrix, "run_issue", lambda n, s, vs, src, repeats: calls.append((n, s.name, vs, src)) or {"outcome": {}})
    a = argparse.Namespace(source="blocks", issue=None, versions=None, repeats=1, refresh_dev=False)
    cli.cmd_matrix(a)
    assert [c[:2] for c in calls] == [("agent__y", "agent__y.py"), ("tools__x", "tools__x.py")]
    assert calls[0][2][0] == cli.BLOCKS_FROM and calls[0][2][-1] == "dev" and calls[0][3] == "blocks"
    calls.clear()
    cli.cmd_matrix(argparse.Namespace(**{**vars(a), "issue": "tools__x", "versions": "0.1.27"}))
    assert calls == [("tools__x", "tools__x.py", ["0.1.27"], "blocks")]
