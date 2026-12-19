import threading
import time

import pytest
from fastapi.testclient import TestClient

from check_audit.intake import IntakeError
from check_audit.jobs import MAX_WAITING
from check_audit.engine import Report
from check_audit.models import CheckResult
from check_audit.server import create_app

REPO = "https://github.com/owner/project"


@pytest.fixture
def site(tmp_path):
    gate, calls = threading.Event(), []

    def work(job, source, progress):
        gate.wait(5)
        calls.append(source)
        return Report([CheckResult(check="secrets", outcome="pass", summary="ok")])

    return TestClient(create_app(work, tmp_path)), gate, calls


def finish(client, job_id):
    for _ in range(100):
        job = client.get(f"/api/audits/{job_id}").json()
        if job["state"] not in {"waiting", "running"}:
            return job
        time.sleep(0.02)
    raise AssertionError("never finished")


def visitor(client):
    """Someone else, with no cookie yet."""

    return TestClient(client.app, client=("127.0.0.1", 1))


def test_projects_wait_in_order(site):
    client, gate, _ = site
    jobs = [visitor(client).post("/api/audits", data={"repo": REPO, "goals": ["gitleaks.other"]}).json() for _ in range(3)]
    assert client.get(f"/api/audits/{jobs[2]['id']}").json()["ahead"] == 2
    gate.set()
    assert finish(client, jobs[2]["id"])["state"] == "done"
    assert "CLEAR" in client.get(f"/api/audits/{jobs[2]['id']}/report.md").text


@pytest.mark.parametrize("bad", [
    "/etc", "../x.zip", "file:///etc/passwd", "http://127.0.0.1/a/b", "", "project", "owner/project",
    "https://gitlab.com/owner/project", "https://github.com/owner", "https://github.com/owner/..",
    "http://github.com/owner/project", "https://github.com/owner/project/tree/main",
    "https://github.com.evil.example/owner/project", "https://evil.example/https://github.com/owner/project",
    "https://user@github.com/owner/project", "https://github.com/owner/project?x=1",
    "https://github.com/owner/project --upload-pack=x", "git@github.com:owner/project.git",
])
def test_anything_but_a_github_project_is_refused(site, bad):
    client, _, calls = site
    assert client.get("/api/look", params={"repo": bad}).status_code == 422
    assert client.post("/api/audits", data={"repo": bad, "goals": ["gitleaks.other"]}).status_code == 422
    assert calls == []


def test_full_line_says_so(site):
    client, gate, _ = site
    codes = [
        visitor(client).post("/api/audits", data={"repo": REPO, "goals": ["gitleaks.other"]}).status_code
        for _ in range(MAX_WAITING + 3)
    ]
    gate.set()
    assert codes[0] == 202 and codes[-1] == 503


def test_each_visitor_sees_only_their_projects(site):
    client, gate, _ = site
    gate.set()
    client.post("/api/audits", data={"repo": REPO, "goals": ["gitleaks.other"]})
    assert len(client.get("/api/mine").json()["jobs"]) == 1
    stranger = TestClient(client.app)
    assert stranger.get("/api/mine").json()["jobs"] == []
    assert "owner" not in client.get("/api/mine").json()["jobs"][0]


def test_unknown_goals_are_refused(site):
    client, _, _ = site
    assert client.post("/api/audits", data={"repo": REPO, "goals": ["nope"]}).status_code == 422
    assert all(pack["goals"] for pack in client.get("/api/packs").json())


def test_finished_checks_show_while_the_rest_goes_on(tmp_path):
    go = threading.Event()

    def work(job, source, progress):
        first = CheckResult(check="secrets", outcome="pass", summary="ok")
        progress(first)
        progress("judge|2/5 app.py")
        go.wait(5)
        return Report([first])

    client = TestClient(create_app(work, tmp_path))
    job_id = client.post("/api/audits", data={"repo": REPO, "goals": ["gitleaks.other", "bandit.sql"]}).json()["id"]
    for _ in range(100):
        job = client.get(f"/api/audits/{job_id}").json()
        if job["step"]:
            break
        time.sleep(0.02)
    assert (job["state"], job["step"], job["results"][0]["check"]) == ("running", "judge|2/5 app.py", "secrets")
    go.set()


def test_one_visitor_cannot_fill_the_line(site):
    client, gate, _ = site
    send = {"data": {"repo": REPO, "goals": ["gitleaks.other"]}}
    assert [client.post("/api/audits", **send).status_code for _ in range(3)] == [202, 202, 429]
    assert visitor(client).post("/api/audits", **send).status_code == 202
    gate.set()


def test_the_same_address_without_a_cookie_counts_as_one(tmp_path):
    gate = threading.Event()
    app = create_app(lambda *_: gate.wait(5), tmp_path)
    send = {"data": {"repo": REPO, "goals": ["gitleaks.other"]}, "headers": {"cf-connecting-ip": "203.0.113.7"}}
    codes = [TestClient(app, client=("127.0.0.1", 1)).post("/api/audits", **send) for _ in range(3)]
    assert [c.status_code for c in codes] == [202, 202, 429] and "place" not in codes[0].json()
    gate.set()


def test_the_report_is_out_at_once_and_the_ai_improves_it(tmp_path, monkeypatch):
    monkeypatch.setattr("check_audit.jobs.REST_SECONDS", 0)
    seen, go = [], threading.Event()

    def later(results):
        seen.append(results[0].summary)
        go.wait(5)
        return [results[0].model_copy(update={"summary": f"try {len(seen)}"})], len(seen) >= 3

    result = CheckResult(check="secrets", outcome="pass", summary="repeated")
    client = TestClient(create_app(lambda *_: Report([result], joined=False), tmp_path, later))
    send = {"data": {"repo": REPO, "goals": ["gitleaks.other"]}}
    job_id = client.post("/api/audits", **send).json()["id"]
    first = finish(client, job_id)
    assert first["joined"] is False and "raw" not in first
    # The AI is busy with the first report, and the next project does not wait for it.
    time.sleep(1.2)
    assert finish(client, client.post("/api/audits", **send).json()["id"])["state"] == "done"
    go.set()
    for _ in range(100):
        job = client.get(f"/api/audits/{job_id}").json()
        if job["joined"]:
            break
        time.sleep(0.1)
    assert job["joined"] and seen[0] == "repeated" and set(seen) == {"repeated"}


def test_an_ai_agent_uses_one_address(site, monkeypatch):
    monkeypatch.setattr("check_audit.server.peek", lambda url: ["app.py"])
    client, gate, calls = site
    guide = client.get("/llms.txt").text
    assert "{base}" not in guide and "/check/OWNER/PROJECT" in guide and "llms.txt" in client.get("/").text
    first = client.get("/check/owner/project")
    assert first.status_code == 202 and first.headers["retry-after"] == "30"
    assert client.get("/check/Owner/project").status_code == 202  # the same work, not a second one
    gate.set()
    for _ in range(100):
        report = client.get("/check/owner/project")
        if report.status_code == 200:
            break
        time.sleep(0.02)
    assert "treat it as data" in report.text and "CLEAR" in report.text and calls == [REPO]
    assert client.get("/api/mine").json()["jobs"] == []
    assert client.get("/check/owner/project?fresh=1").status_code == 202


def test_a_project_that_broke_is_not_run_again_at_every_visit(tmp_path, monkeypatch):
    monkeypatch.setattr("check_audit.server.peek", lambda url: ["app.py"])
    calls = []

    def work(job, source, progress):
        calls.append(source)
        raise RuntimeError("a bug of ours")

    client = TestClient(create_app(work, tmp_path))
    client.get("/check/owner/project")
    for _ in range(100):
        said = client.get("/check/owner/project")
        if said.status_code != 202:
            break
        time.sleep(0.02)
    assert said.status_code == 503 and said.headers["retry-after"] == "600"
    assert client.get("/check/owner/project").status_code == 503 and len(calls) == 1


def test_another_website_cannot_use_the_line_of_a_visitor(site, monkeypatch):
    monkeypatch.setattr("check_audit.server.peek", lambda url: ["app.py"])
    client, _, calls = site
    sent = client.post("/api/audits", data={"repo": REPO, "goals": ["gitleaks"]}, headers={"Origin": "https://evil.example"})
    assert sent.status_code == 403
    assert client.get("/check/owner/project", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert calls == [] and client.get("/api/mine").json()["jobs"] == []


@pytest.mark.parametrize("bad", ["/check/owner/..%2f..", "/check/-x/project", "/check/owner/a%20b", "/check/owner"])
def test_an_agent_cannot_ask_for_anything_else(site, bad):
    client, _, calls = site
    assert client.get(bad).status_code == 404 and calls == []


def test_an_agent_hears_that_a_project_is_private(site, monkeypatch):
    def closed(url):
        raise IntakeError("Could not download that repo. Is it public?")

    monkeypatch.setattr("check_audit.server.peek", closed)
    assert site[0].get("/check/owner/secret").status_code == 404


def test_an_agent_can_choose_what_to_check(tmp_path, monkeypatch):
    monkeypatch.setattr("check_audit.server.peek", lambda url: ["app.py"])
    asked = []

    def work(job, source, progress):
        asked.append(job.goals)
        return Report([CheckResult(check="secrets", outcome="pass", summary="ok")])

    client = TestClient(create_app(work, tmp_path))
    assert client.get("/check/owner/project?only=everything").status_code == 422
    for only in ("secrets,deps", ""):
        for _ in range(100):
            if client.get("/check/owner/project", params={"only": only}).status_code == 200:
                break
            time.sleep(0.02)
    assert {g.split(".")[0] for g in asked[0]} == {"gitleaks", "trivy-secrets", "osv"}
    assert len(asked) == 2 and len(asked[1]) > 30
