import re

from fixwatch import report, site

REC = {"issue": 474, "verdict": {"verdict": "FIXED", "first_fixed_in": "0.1.25"}, "check": "checks/474.py",
       "outcome": {"0.1.24": "BUG", "0.1.25": "FIXED", "0.1.27": "FIXED", "dev": "FIXED"},
       "runs": {"0.1.24": [{"rc": 1, "stdout_tail": "BUG: crashes </script>\n"}],
                "0.1.25": [{"rc": 0, "stdout_tail": "noise\nFIXED: handler ran\n"}]}}
ISSUES = {474: {"title": "positional-only <tools> <!--<script>"}, 500: {"title": "not checkable"}}


def test_site_builds_from_fixture_results(monkeypatch, tmp_path):
    monkeypatch.setattr(site, "load_current", lambda source: ([REC], 0))
    monkeypatch.setattr(site, "_load", lambda name: {"accepted_fixes.json": {"474": [833]}}.get(name, {}))
    monkeypatch.setattr(site, "load_wheels", lambda: {"0.1.25": {"filename": "w.whl", "sha256": "ab" * 32}})
    d = site.collect(ISSUES, {500: {"status": "NOT_IN_WHEEL", "reason": "repo only"}})
    assert d["counts"] == {"labelled": 2, "checkable": 1, "shipped": 1, "unverified": 1}
    row = d["rows"][0]
    assert row["cells"][:2] == ["BUG", "ok"] and row["control"] == "0.1.24" and row["sha256"] == "ab" * 32
    assert row["fixed_out"] == "FIXED: handler ran" and row["bug_v"] == "0.1.24"
    html = site.render(d)
    assert re.search(r"awaiting-release</dt><dd>2<", html) and "Fix shipped in a released wheel</dt><dd>1<" in html
    assert "#500" in html and "repo only" in html and "&lt;tools&gt;" in html
    assert html.count("</script>") == 2  # the embedded output cannot close the data block
    assert "<!--" not in html  # a title cannot switch the parser into the double-escaped script state
    # self-contained: no external scripts, styles or fonts
    assert not re.search(r"<script[^>]+src=|<link[^>]+stylesheet|@import|url\(", html)
    assert "—" not in html
