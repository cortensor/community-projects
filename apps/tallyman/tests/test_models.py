import hashlib

from tallyman import store
from tallyman.models import Check, IssueCase, MergedPR, ProbeRun, Thread, Comment, Verdict


def test_check_accepts_probe_json_with_pass_key():
    c = Check.model_validate({"id": "c1", "claim": "x", "pass": True, "observed": "ok", "bug_specific": True})
    assert c.passed is True
    assert c.model_dump(by_alias=True)["pass"] is True
    assert c.scope == "here"


def test_models_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("TALLYMAN_RESULTS", str(tmp_path))
    case = IssueCase(number=857, title="t", url="u", acceptance_note="note",
                     merged_prs=[MergedPR(number=871, merge_sha="73bf8bdf", first_release="0.1.25")],
                     r_prev="0.1.24", r_fix="0.1.25")
    store.write_json(store.results_dir(857) / "case.json", case)
    assert store.read_case(857) == case
    run = ProbeRun(version="0.1.25", platform="win", checks=[Check(id="c1", passed=True, bug_specific=True)])
    v = Verdict(issue=857, verdict="ACCEPTED", prev=run, fix=run)
    store.write_json(store.results_dir(857) / "verdict.json", v)
    assert store.read_verdict(857) == v
    assert [x.issue for x in store.all_verdicts()] == [857]


def test_thread_text_truncates():
    t = Thread(number=1, title="t", url="u", body="b" * 100, comments=[Comment(author="a", created="2026-12-01", body="c" * 100)])
    assert "**a** (2026-12-01)" in t.as_text()
    assert t.as_text(max_chars=80).endswith("[thread truncated]")


def test_sha256_text():
    assert store.sha256_text("a") == hashlib.sha256(b"a").hexdigest()


def test_crashed_flag():
    assert ProbeRun(version="1", platform="p").crashed
    assert ProbeRun(version="1", platform="p", checks=[Check(id="crash")]).crashed
    assert not ProbeRun(version="1", platform="p", checks=[Check(id="c1")]).crashed
