from fixwatch import report

REC = {"issue": 474, "verdict": {"verdict": "FIXED", "first_fixed_in": "0.1.25"},
       "outcome": {"0.1.24": "BUG", "0.1.25": "FIXED", "0.1.27": "FIXED", "dev": "FIXED"},
       "runs": {}}
ISSUES = {474: {"title": "positional-only tools"}}
FIXES = {"474": {"prs": [{"number": 500}, {"number": 614}]}}


def render(monkeypatch, thread, wheels=None):
    monkeypatch.setattr(report, "load_current", lambda source: ([REC], 0))
    return report.acceptance(ISSUES, FIXES, accepted={"474": [500, 833]}, thread=thread, wheels=wheels or {})


def test_accepted_fix_column_and_other_prs(monkeypatch):
    out = render(monkeypatch, {})
    assert out.startswith("# Shipped-fix evidence")
    assert "not the maintainer's full acceptance checklist" in out
    assert "openminion/openminion#1217" in out
    assert "Verified in thread" not in out
    row = next(line for line in out.splitlines() if line.startswith("| [#474]"))
    assert "| #500 + #833 | 0.1.25 | 0.1.24 | #614 |" in row


def test_verified_in_thread_column(monkeypatch):
    url = "https://github.com/OpenMinion/openminion/issues/474#c1"
    out = render(monkeypatch, {"474": {"accepted_fix": [833], "held": None, "published_verification":
                                       {"versions": ["0.1.25", "0.1.26"], "by": "alice", "url": url}}})
    assert "| Verified in thread |" in out
    assert f"| [0.1.25, 0.1.26]({url}) by alice |" in out
    out = render(monkeypatch, {"474": {"published_verification": None, "held": {"reason": "a | b", "url": ""}}})
    assert "| held: a / b |" in out
    out = render(monkeypatch, {"999": {}})  # file present, issue missing: blank cell
    assert "| 0.1.24 |  | #614 |" in out


def test_not_yet_cell_is_not_a_failed_control():
    r = {"outcome": {"0.1.24": "ERROR"}, "runs": {"0.1.24": [{"rc": 3, "stdout_tail": "x not in this version: y"}] * 3}}
    assert report.not_yet(r, "0.1.24")
    r["runs"]["0.1.24"][0] = {"rc": 3, "stdout_tail": "Traceback"}
    assert not report.not_yet(r, "0.1.24")


def test_thread_counts_come_from_the_file(monkeypatch):
    out = render(monkeypatch, {"474": {"published_verification": None, "held": None}})
    assert "For 1 of the 1, no published-package verification" in out and "0 already have one, and 0 are held" in out


SHA = "ab" * 32
PYPI = {"urls": [{"packagetype": "sdist", "filename": "openminion-0.1.25.tar.gz", "digests": {"sha256": "cd" * 32}},
                 {"packagetype": "bdist_wheel", "filename": "openminion-0.1.25-py3-none-any.whl",
                  "digests": {"sha256": SHA}, "upload_time_iso_8601": "2026-12-03T04:48:37.1Z"}]}


def test_wheel_sha256_from_pypi_json_into_reports(monkeypatch):
    from fixwatch.cli import wheel_entry
    w = wheel_entry(PYPI)
    assert w == {"filename": "openminion-0.1.25-py3-none-any.whl", "sha256": SHA, "upload_time": "2026-12-03T04:48:37.1Z"}
    assert wheel_entry({"urls": []}) is None
    assert f"| 0.1.25 PyPI `{SHA[:12]}`, installed: not recorded |" in render(monkeypatch, {}, {"0.1.25": w})
    out = "\n".join(report.wheels_section(["0.1.24", "0.1.25"], {"0.1.25": w}))
    assert f"| 0.1.25 | {w['filename']} | `{SHA[:12]}` | 2026-12-03 04:48 |" in out
    assert f"{SHA}  {w['filename']}" in out and "0.1.24" not in out
