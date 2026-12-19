"""Any-package mode: PyPI metadata, hash lines, the scan summary, the issue reader and the gate, all offline."""
import urllib.error

import pytest

from fixwatch import extract, project, runner


def file(when, sha, yanked=False):
    return {"upload_time": when, "digests": {"sha256": sha}, "yanked": yanked}


PYPI = {"info": {"name": "Demo-Pkg"}, "releases": {
    "1.10": [file("2026-03-01T10:00:00", "c" * 64)], "1.2": [file("2026-01-01T10:00:00", "b" * 64), file("2026-01-01T10:01:00", "a" * 64)],
    "1.9": [file("2026-02-01T10:00:00", "d" * 64, yanked=True)], "1.11rc1": [file("2026-03-05T10:00:00", "e" * 64)], "1.3": []}}


@pytest.fixture(autouse=True)
def no_spec(monkeypatch):
    monkeypatch.setattr(extract, "read_spec", lambda text, agent_id: ({}, {"agent": "bug_reader", "verdict": "NO_SPEC"}))


@pytest.fixture
def demo():
    return project.from_pypi("demo-pkg", get=lambda url: PYPI)


def test_final_releases_in_order_without_yanked_or_empty_ones(demo):
    assert (demo.package, demo.module, list(demo.releases)) == ("Demo-Pkg", "demo_pkg", ["1.2", "1.10"])
    assert demo.requirement("1.2") == f"Demo-Pkg==1.2 --hash=sha256:{'a' * 64} --hash=sha256:{'b' * 64}"
    assert demo.as_of == "2026-03-03T00:00:00Z"
    assert project.pick(demo, "1.3") == ["1.10"] and project.pick(demo, None, limit=1) == ["1.10"]


@pytest.mark.parametrize("name", ["-r evil.txt", "a b", "pkg==1", "../x", ""])
def test_a_name_that_is_not_a_package_never_reaches_the_network(name):
    with pytest.raises(SystemExit):
        project.from_pypi(name, get=lambda url: pytest.fail("asked PyPI"))


@pytest.mark.parametrize("error, says", [(urllib.error.HTTPError("u", 404, "Not Found", {}, None), "check the name"),
                                         (urllib.error.URLError("no network"), "cannot reach")])
def test_a_mistyped_package_or_no_network_is_one_line(monkeypatch, error, says):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(project.urllib.request, "urlopen", fail)
    with pytest.raises(SystemExit, match=says):
        project.from_pypi("clickk")


def test_issue_url_must_be_a_github_issue():
    seen = []
    got = project.fetch_issue("https://github.com/o/r/issues/7#x", get=lambda u: seen.append(u) or {
        "number": 7, "title": "t", "body": None, "created_at": "2026-02-01T00:00:00Z"})
    assert seen == ["https://api.github.com/repos/o/r/issues/7"] and got["body"] == ""
    with pytest.raises(SystemExit):
        project.fetch_issue("https://github.com.evil.test/o/r/issues/7", get=lambda u: pytest.fail("asked"))


def run(out, rc):
    return runner.Run("x", rc, 0.1, out, "", "0")


def test_scan_reports_a_regression_and_names_releases_without_an_answer(demo, monkeypatch, tmp_path):
    for v in ("1.4", "1.5", "1.6"):
        demo.releases[v] = demo.releases["1.10"]
    says = {"1.2": run("FIXED: ok", 0), "1.4": run("BUG: no", 1), "1.5": run("BUG: no", 0), "1.6": run("FIXED: ok", 0)}
    monkeypatch.setattr(runner, "run_once", lambda script, v, project: says[v])
    rec = project.scan(demo, tmp_path / "c.py", list(says), log=lambda s: None)
    assert list(rec["outcome"].values()) == ["FIXED", "BUG", "ERROR", "FIXED"]  # "BUG:" with exit 0 is no answer
    assert project.summary(rec) == "Demo-Pkg: broke in 1.4, fixed in >1.4,<=1.6; bug seen on 1.4; no answer on 1.5"
    rec["outcome"]["1.4"] = "FIXED"
    assert project.summary(rec) == "Demo-Pkg: the bug did not show on the 3 releases that gave an answer; no answer on 1.5"


def test_still_broken_and_already_broken():
    from fixwatch.verdict import verdict
    row = {"1.2": "BUG", "1.10": "BUG"}
    assert project.summary({"package": "p", "outcome": row, "verdict": verdict(row)}) == (
        "p: already broken in 1.2, the oldest release that ran, not fixed in the newest release; bug seen on 1.2, 1.10")


def test_gate_wants_the_projects_own_module(demo):
    assert extract.uses_module("import demo_pkg", demo.module) and not extract.uses_module("import openminion", demo.module)
    assert extract.reported_version("2026-02-15T00:00:00Z", demo) == "1.2"
    assert extract.digest("x", "1.2", demo) != extract.digest("x", "1.2")  # an approval for one package is not one for another
    text = extract.instructions_for(7, demo)
    assert "Demo-Pkg" in text and "demo_pkg" in text and "openminion" not in text.lower()


def test_try_check_runs_nothing_until_the_issue_was_read(demo, monkeypatch):
    ran, log, reads = [], [], []
    monkeypatch.setattr(runner, "run_once", lambda *a, **k: ran.append(a) or run("BUG: x", 1))
    check = extract.make_try_check(log, demo, reads)
    read = extract.make_read_issue({"number": 7, "title": "t", "body": "b"}, "1.2", reads)
    call = lambda t, **k: getattr(t, "func", t)(**k)
    assert "read_issue first" in call(check, code="import demo_pkg", version="1.2")["error"] and not ran
    assert call(read)["title"] == "t"
    assert call(check, code="import demo_pkg", version="1.2")["exit_code"] == 1 and len(ran) == 1


def test_a_turn_the_sdk_turned_down_is_sent_again(demo, monkeypatch, tmp_path):
    """The canned refusal is retried; a normal reply is not."""
    from types import SimpleNamespace
    sent, answers = [], [extract.TASK_REFUSED, "REFUSE NO_RUNNABLE_REPRO: needs a display"]

    class FakeAgent:
        def __init__(self, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def run_stream(self, text, **k):
            sent.append(text)
            return SimpleNamespace(text=answers[len(sent) - 1], stats=None)
    monkeypatch.setattr(extract, "Agent", FakeAgent)
    monkeypatch.setattr(extract, "TRACES", tmp_path)
    res = extract.extract({"number": 7, "title": "t", "body": "SECRET BODY", "createdAt": "2026-02-15T00:00:00Z"}, project=demo)
    assert len(sent) == 2 and sent[0] == sent[1] and "SECRET BODY" not in sent[0]
    assert (res.status, res.code, res.usage["turns"]) == ("NO_RUNNABLE_REPRO", None, 2)


@pytest.mark.parametrize("code,calls", [("PROVIDER_ERROR", 3), ("AUTH_ERROR", 1)])
def test_a_failed_provider_call_is_sent_again_but_a_bad_key_is_not(demo, monkeypatch, tmp_path, code, calls):
    sent = []

    class FakeAgent:
        def __init__(self, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def run_stream(self, text, **k):
            sent.append(text)
            raise extract.ProviderError("router_error", code=code)
    monkeypatch.setattr(extract.time, "sleep", lambda s: None)
    monkeypatch.setattr(extract, "Agent", FakeAgent)
    monkeypatch.setattr(extract, "TRACES", tmp_path)
    res = extract.extract({"number": 7, "title": "t", "body": "b", "createdAt": "2026-02-15T00:00:00Z"}, project=demo)
    assert len(sent) == calls and res.code is None and code in res.reason
