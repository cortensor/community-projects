"""Issue triage: snapshot, schema, mechanical checks, final triage, verify, gh fetch (canned) and
an offline end-to-end triage job (slow)."""
import io
import json
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from hallmarked.bundle import BundleWriter
from hallmarked.canon import canonical_json
from hallmarked.checks import CHECKS_VERSION, check_for_kind, check_review
from hallmarked.models import FindingStatus
from hallmarked.rubric import load_rubric
from hallmarked.signing import generate_keypair
from hallmarked.triage import (TRIAGE_KIND, TriageSnapshot, check_triage, fetch_triage_snapshot,
                               gh_runner, parse_triage, tool_list_issues, tool_read_file_lines, triage_final)
from hallmarked.verify import verify_bundle

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "triage" / "openminion-1030"
TRIAGE_RUBRIC_DIR = ROOT / "rubrics" / "issue-triage"
PROBES = "src/openminion/services/health/probes.py"
SESSION_LINE = 164
SESSION_QUOTE = "def probe_provider_session(config: Any, provider_name: str) -> ProbeResult | None:"
N_QUESTIONS = 3


@pytest.fixture
def tsnap():
    return TriageSnapshot(FIXTURE)


@pytest.fixture
def trubric():
    return load_rubric(TRIAGE_RUBRIC_DIR)


def ref_finding(**over):
    data = dict(file=PROBES, line_start=SESSION_LINE, line_end=SESSION_LINE, quote=SESSION_QUOTE,
                claim="the session probe reads static config fields, which is part 2 of the issue",
                severity="major", severity_reason="doctor reports a false failure", symbols=[],
                outside_diff=False, suggested_patch=None)
    data.update(over)
    return data


def triage_json(labels=("bug", "area:providers"), duplicates=None, findings=None, reply="Thanks, this overlaps #1028.",
                **extra):
    obj = {"summary": "three Cortensor router bugs in one report",
           "proposed_labels": list(labels),
           "duplicates": duplicates if duplicates is not None else [
               {"issue": 1028, "reason": "same probe_provider_session env override bug"}],
           "findings": findings if findings is not None else [ref_finding()],
           "reply_draft": reply, **extra}
    return json.dumps(obj)


def statuses(items):
    return [c.status.value for c in items]


# -- fixture snapshot ----------------------------------------------------------------------------

def test_fixture_snapshot_loads(tsnap):
    d = tsnap.data
    assert (d.repo, d.issue.number, d.head_sha) == ("openminion/openminion", 1030,
                                                     "a9a798c2e2ee2c6b0667b66fdb67803b044f1475")
    assert tsnap.base_sha == tsnap.head_sha and tsnap.diff == "" and tsnap.changed() == {}
    assert "bug" in d.labels and 1028 in d.issue_numbers() and PROBES in tsnap.tree()
    assert tsnap.read_lines(PROBES)[SESSION_LINE - 1] == SESSION_QUOTE
    assert tsnap.read_lines("no/such.py") is None and tsnap.read_lines("../x") is None
    assert "probe_provider_session" in tsnap.identifiers()


def test_tree_path_without_text_is_lookup_error(tmp_path):
    import shutil
    shutil.copytree(FIXTURE, tmp_path / "s")
    (tmp_path / "s" / "files" / PROBES).unlink()
    with pytest.raises(LookupError):
        TriageSnapshot(tmp_path / "s").read_lines(PROBES)


def test_snapshot_tools(tsnap):
    assert all(i["number"] != 1030 for i in tool_list_issues(tsnap))
    assert [i["number"] for i in tool_list_issues(tsnap, "probe_provider_session")] == [1028]
    out = tool_read_file_lines(tsnap, PROBES, SESSION_LINE, SESSION_LINE)
    assert out["lines"] == [f"{SESSION_LINE}: {SESSION_QUOTE}"]
    assert "error" in tool_read_file_lines(tsnap, "missing.py", 1, 2)


# -- rubric ----------------------------------------------------------------------------------------

def test_triage_rubric_kind_and_code_review_dump_unchanged(trubric):
    assert trubric.kind == TRIAGE_KIND and len(trubric.judge_questions) == N_QUESTIONS
    assert trubric.model_dump()["kind"] == "triage"
    code = load_rubric(ROOT / "rubrics" / "code-review")
    assert code.kind is None and "kind" not in code.model_dump() and "kind" not in code.model_dump(mode="json")


# -- schema ----------------------------------------------------------------------------------------

def test_parse_triage_strict():
    review, err = parse_triage(triage_json())
    assert err is None and review.duplicates[0].issue == 1028
    assert parse_triage(triage_json(no_issues_found=False))[0] is None
    assert parse_triage("[]")[1] == "not a single JSON object: top level is list"
    assert parse_triage(json.dumps({"summary": "s"}))[1] == "reply_draft: missing"
    assert parse_triage(triage_json(duplicates=[{"issue": "1028", "reason": "r"}]))[0] is None


# -- mechanical checks -----------------------------------------------------------------------------

def test_clean_triage_is_upheld_and_acceptable(tsnap, trubric):
    c = check_triage(triage_json(), tsnap, tsnap.data, trubric)
    assert c.schema_valid and c.mechanically_acceptable
    assert statuses(c.labels) == ["upheld", "upheld"] and statuses(c.duplicates) == ["upheld"]
    assert c.reply.status is FindingStatus.upheld
    assert (c.passed, c.fabricated, c.unsupported) == (4, 0, 0)
    assert c.checks_version == CHECKS_VERSION


def test_invented_label_is_fabricated(tsnap, trubric):
    c = check_triage(triage_json(labels=["bug", "needs-triage"]), tsnap, tsnap.data, trubric)
    assert statuses(c.labels) == ["upheld", "fabricated"]
    assert "not in the repository's label set" in c.labels[1].outcomes[0].detail
    assert c.fabricated == 1 and not c.mechanically_acceptable


def test_label_match_is_exact(tsnap, trubric):
    c = check_triage(triage_json(labels=["Bug"]), tsnap, tsnap.data, trubric)
    assert statuses(c.labels) == ["fabricated"]


def test_invented_duplicate_is_fabricated(tsnap, trubric):
    c = check_triage(triage_json(duplicates=[{"issue": 99999, "reason": "made up"}]), tsnap, tsnap.data, trubric)
    assert statuses(c.duplicates) == ["fabricated"]
    assert c.duplicates[0].outcomes[0].name == "issue_exists" and not c.mechanically_acceptable


def test_real_duplicates_upheld(tsnap, trubric):
    dups = [{"issue": 1028, "reason": "probe env overrides"}, {"issue": 1026, "reason": "completion prompt labels"}]
    c = check_triage(triage_json(duplicates=dups), tsnap, tsnap.data, trubric)
    assert statuses(c.duplicates) == ["upheld", "upheld"]


def test_self_duplicate_and_empty_reason_unsupported(tsnap, trubric):
    dups = [{"issue": 1030, "reason": "itself"}, {"issue": 1028, "reason": "  "}]
    c = check_triage(triage_json(duplicates=dups), tsnap, tsnap.data, trubric)
    assert statuses(c.duplicates) == ["unsupported", "unsupported"]
    assert [c.duplicates[0].outcomes[-1].name, c.duplicates[1].outcomes[-1].name] == ["not_self", "reason_given"]
    assert c.unsupported == 2 and c.fabricated == 0


def test_finding_quoting_real_file_is_upheld_without_diff_step(tsnap, trubric):
    c = check_triage(triage_json(), tsnap, tsnap.data, trubric)
    assert statuses(c.findings) == ["upheld"]
    assert [o.name for o in c.findings[0].outcomes] == ["path_safe", "file_exists", "lines_in_file",
                                                        "quote_length", "quote_matches", "severity_reason"]


def test_finding_rules_follow_plan_1(tsnap, trubric):
    findings = [ref_finding(file="src/openminion/nope.py"),  # not in the tree
                ref_finding(line_start=10, line_end=10),  # quote elsewhere, unique: misplaced
                ref_finding(quote="def probe_provider_session(config, name):"),  # quote not in file
                ref_finding(severity_reason="")]
    c = check_triage(triage_json(findings=findings), tsnap, tsnap.data, trubric)
    assert statuses(c.findings) == ["fabricated", "misplaced", "fabricated", "unsupported"]
    assert (c.findings[1].corrected_line_start, c.findings[1].corrected_line_end) == (SESSION_LINE, SESSION_LINE)


def test_command_reference_quotes_pyproject(tsnap, trubric):
    f = ref_finding(file="pyproject.toml", line_start=176, line_end=176,
                    quote='openminion = "openminion.cli.main:entrypoint"',
                    claim="the openminion console script exists", severity="nit", severity_reason="context")
    c = check_triage(triage_json(findings=[f]), tsnap, tsnap.data, trubric)
    assert statuses(c.findings) == ["upheld"]


def test_empty_reply_is_unsupported_and_not_acceptable(tsnap, trubric):
    c = check_triage(triage_json(reply="   "), tsnap, tsnap.data, trubric)
    assert c.reply.status is FindingStatus.unsupported
    assert c.reply.outcomes[0].name == "reply_not_empty"
    assert c.unsupported == 1 and c.fabricated == 0 and not c.mechanically_acceptable


def test_nothing_proposed_is_not_acceptable(tsnap, trubric):
    c = check_triage(triage_json(labels=[], duplicates=[], findings=[]), tsnap, tsnap.data, trubric)
    assert c.passed == 0 and not c.mechanically_acceptable


def test_schema_invalid_triage(tsnap, trubric):
    c = check_triage("not json", tsnap, tsnap.data, trubric)
    assert not c.schema_valid and c.reply is None and not c.mechanically_acceptable


def test_check_for_kind_dispatch(tsnap, trubric, snap, rubric):
    from conftest import review_with
    raw = review_with()
    assert check_for_kind(None, raw, snap, rubric) == check_review(raw, snap, rubric)
    assert check_for_kind("triage", triage_json(), tsnap, trubric, tsnap.data) == \
        check_triage(triage_json(), tsnap, tsnap.data, trubric)
    with pytest.raises(ValueError):
        check_for_kind("triage", triage_json(), tsnap, trubric)
    with pytest.raises(ValueError):
        check_for_kind("release-notes", raw, snap, rubric)


def test_code_review_finding_check_keeps_diff_step(snap, rubric):
    from conftest import review_with
    c = check_review(review_with(), snap, rubric)
    assert "in_diff" in [o.name for o in c.findings[0].outcomes]


# -- final triage ------------------------------------------------------------------------------------

def test_triage_final_lists_accepted_triage(tsnap, trubric):
    from hallmarked.judging import JudgedFinding, ReviewRecord
    from hallmarked.models import Finding

    good, bad = triage_json(), triage_json(labels=["invented"])
    recs = []
    for w, raw in (("w1", good), ("w2", bad)):
        recs.append(ReviewRecord(worker=w, model=f"m-{w}", attempt=1, review=parse_triage(raw)[0],
                                 check=check_triage(raw, tsnap, tsnap.data, trubric)))
    judged = [JudgedFinding(writer=w, writer_model=f"m-{w}", attempt=1, index=0, severity="major",
                            mechanical_status="upheld", finding=Finding(**ref_finding()), judges=["j1", "j2"],
                            votes=["uphold", "uphold"], outcome="upheld_by_judges", reason="judges agree")
              for w in ("w1", "w2")]
    data, text, accepted = triage_final(recs, judged, {"id": "j", "base_sha": "b", "head_sha": "h",
                                                       "rubric": "issue-triage"})
    assert accepted == ["w1.attempt1"]
    assert data["triage"] == [{"review": "w1.attempt1", "proposed_labels": ["bug", "area:providers"],
                               "duplicates": [{"issue": 1028, "reason": "same probe_provider_session env override bug"}],
                               "reply_draft": "Thanks, this overlaps #1028."}]
    assert len(data["findings"]) == 1 and data["findings"][0]["found_by"] == ["w1", "w2"]
    assert "# Triage" in text and "- duplicate of #1028" in text


# -- verify ------------------------------------------------------------------------------------------

def triage_bundle(root: Path, tsnap, trubric, raw: str, *, check_data=None, override=None):
    """A signed triage bundle with one sealed review and its check (no judging phase)."""
    from hallmarked.reply import record_reply

    priv, pub = generate_keypair()
    job = {"id": "t", "kind": TRIAGE_KIND, "checks_version": CHECKS_VERSION, "rubric": trubric.model_dump(),
           "target": {"repo": tsnap.data.repo, "issue": tsnap.data.issue.number, "head_sha": tsnap.head_sha}}
    w = BundleWriter(root, job)
    w.add_snapshot(tsnap)
    w.add_snapshot_json("triage.json", tsnap.data.model_dump(mode="json"))
    record_reply(w, "w1", 1, raw, raw)
    data = check_data or tsnap.data
    check = check_triage(raw, tsnap, data, trubric)
    if override is not None:
        check = override(check)
    w.add_check("w1", 1, check, parse_triage(raw)[0], tsnap)
    w.close(priv)
    return root, pub


def test_triage_bundle_verifies(tmp_path, tsnap, trubric):
    root, pub = triage_bundle(tmp_path / "b", tsnap, trubric, triage_json())
    report = verify_bundle(root, pub)
    assert report.ok, report.failures
    assert report.rechecked == 1
    assert (root / "snapshot" / "files" / PROBES).is_file()
    assert json.loads((root / "snapshot" / "triage.json").read_text())["labels"] == tsnap.data.labels


def test_tampered_label_set_fails_recheck(tmp_path, tsnap, trubric):
    # the check was computed against a label set holding the invented label; the bundle's own
    # triage.json does not hold it, so the re-run differs
    forged = tsnap.data.model_copy(update={"labels": [*tsnap.data.labels, "needs-triage"]})
    root, pub = triage_bundle(tmp_path / "b", tsnap, trubric, triage_json(labels=["needs-triage"]),
                              check_data=forged)
    report = verify_bundle(root, pub)
    assert [(f.stage, f.record) for f in report.failures] == [("recheck", "checks/w1.attempt1.json")]


def test_tampered_duplicate_list_fails_recheck(tmp_path, tsnap, trubric):
    forged = tsnap.data.model_copy(update={"issues": [*tsnap.data.issues,
                                                      tsnap.data.issues[0].model_copy(update={"number": 99999})]})
    root, pub = triage_bundle(tmp_path / "b", tsnap, trubric,
                              triage_json(duplicates=[{"issue": 99999, "reason": "r"}]), check_data=forged)
    report = verify_bundle(root, pub)
    assert [(f.stage, f.record) for f in report.failures] == [("recheck", "checks/w1.attempt1.json")]


def test_forged_triage_check_record_fails_recheck(tmp_path, tsnap, trubric):
    def forge(c):
        labels = [x.model_copy(update={"status": FindingStatus.upheld}) for x in c.labels]
        return c.model_copy(update={"labels": labels, "fabricated": 0, "passed": c.passed + 1,
                                    "mechanically_acceptable": True})
    root, pub = triage_bundle(tmp_path / "b", tsnap, trubric, triage_json(labels=["needs-triage"]), override=forge)
    report = verify_bundle(root, pub)
    assert ("recheck", "checks/w1.attempt1.json") in [(f.stage, f.record) for f in report.failures]


def test_triage_snapshot_record_must_match_snapshot(tmp_path, tsnap, trubric):
    priv, pub = generate_keypair()
    job = {"id": "t", "kind": TRIAGE_KIND, "checks_version": CHECKS_VERSION, "rubric": trubric.model_dump(),
           "target": {"repo": tsnap.data.repo, "issue": 1, "head_sha": tsnap.head_sha}}
    w = BundleWriter(tmp_path / "b", job)
    w.add_snapshot(tsnap)
    w.add_snapshot_json("triage.json", tsnap.data.model_copy(update={"tree": [PROBES]}).model_dump(mode="json"))
    w.close(priv)
    failures = verify_bundle(tmp_path / "b", pub).failures
    details = " | ".join(f.detail for f in failures if f.stage == "triage")
    assert "tree.txt" in details and "target" in details


def test_triage_bundle_without_triage_json_fails(tmp_path, tsnap, trubric):
    priv, pub = generate_keypair()
    job = {"id": "t", "kind": TRIAGE_KIND, "checks_version": CHECKS_VERSION, "rubric": trubric.model_dump(),
           "target": {"repo": tsnap.data.repo, "issue": 1030, "head_sha": tsnap.head_sha}}
    w = BundleWriter(tmp_path / "b", job)
    w.add_snapshot(tsnap)
    raw = triage_json()
    w.seal_review("w1", 1, raw)
    w.add_check("w1", 1, check_triage(raw, tsnap, tsnap.data, trubric), parse_triage(raw)[0], tsnap)
    w.close(priv)
    failures = verify_bundle(tmp_path / "b", pub).failures
    assert ("triage", "snapshot/triage.json") in [(f.stage, f.record) for f in failures]
    assert ("recheck", "checks/w1.attempt1.json") in [(f.stage, f.record) for f in failures]


def test_kind_and_rubric_kind_must_agree(tmp_path, snap, rubric, trubric):
    from conftest import build_bundle
    root, pub, _ = build_bundle(tmp_path / "b", snap, trubric)  # code-review job.json, triage rubric
    assert ("triage", "job.json") in [(f.stage, f.record) for f in verify_bundle(root, pub).failures]
    root, pub, _ = build_bundle(tmp_path / "c", snap, rubric)
    assert verify_bundle(root, pub).ok


def test_add_snapshot_json_rules(tmp_path, tsnap):
    w = BundleWriter(tmp_path / "b", {"checks_version": "1"})
    with pytest.raises(ValueError):
        w.add_snapshot_json("triage.json", {})  # before add_snapshot
    w.add_snapshot(tsnap)
    for bad in ("meta.json", "tree.txt", "files/x.json", "../x.json", ""):
        with pytest.raises(ValueError):
            w.add_snapshot_json(bad, {})
    w.add_snapshot_json("triage.json", {"a": 1})
    assert (tmp_path / "b" / "snapshot" / "triage.json").read_bytes() == canonical_json({"a": 1})


# -- fetch with gh api (canned runner, no network) -----------------------------------------------

SHA = "a" * 40


def _tarball(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"owner-repo-{SHA[:7]}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo(f"owner-repo-{SHA[:7]}/link.py")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    return buf.getvalue()


def canned_gh(issue_extra=None):
    issue = {"number": 7, "title": "crash on start", "body": None, "labels": [{"name": "bug"}],
             **(issue_extra or {})}
    pages = {
        "repos/o/r/issues/7": json.dumps(issue),
        "repos/o/r/labels?per_page=100": json.dumps([{"name": "bug"}, {"name": "docs"}]) + "\n"
                                         + json.dumps([{"name": "area:cli"}]),
        "repos/o/r/issues?state=open&per_page=100": json.dumps([
            {"number": 7, "title": "crash on start", "state": "open"},
            {"number": 9, "title": "a PR", "state": "open", "pull_request": {}}]) + json.dumps([
            {"number": 3, "title": "start crashes", "state": "open"}]),
        "repos/o/r/issues?state=closed&sort=updated&direction=desc&per_page=100": json.dumps([
            {"number": 2, "title": "old crash", "state": "closed"}]),
        "repos/o/r/commits/HEAD": json.dumps({"sha": SHA}),
    }
    calls = []

    def run(path, paginate):
        calls.append((path, paginate))
        if path == f"repos/o/r/tarball/{SHA}":
            return _tarball({"src/app.py": b"def main():\n    start()\n", "logo.png": b"\x89PNG\x00\x01",
                             "big.txt": b"x" * 600_000})
        return pages[path].encode("utf-8")
    return run, calls


def test_fetch_triage_snapshot_with_canned_gh(tmp_path):
    run, calls = canned_gh()
    snap = fetch_triage_snapshot("o/r", 7, tmp_path, runner=run,
                                 now=lambda: datetime(2026, 12, 8, tzinfo=timezone.utc))
    d = snap.data
    assert snap.root == tmp_path / "o__r" / "issue-7"
    assert (d.repo, d.head_sha, d.fetched_at) == ("o/r", SHA, "2026-12-08T00:00:00Z")
    assert (d.issue.title, d.issue.body, d.issue.labels) == ("crash on start", "", ["bug"])
    assert d.labels == ["area:cli", "bug", "docs"]
    assert [(i.number, i.state) for i in d.issues] == [(2, "closed"), (3, "open"), (7, "open")]
    assert d.tree == ["src/app.py"]  # binary, oversized and symlink entries dropped
    assert snap.read_lines("src/app.py") == ["def main():", "    start()"]
    assert [p for p, _ in calls if "labels" in p or "state=open" in p] and all(
        paginate == ("labels" in p or "state=open" in p) for p, paginate in calls)
    again = fetch_triage_snapshot("o/r", 7, tmp_path, runner=canned_gh()[0])  # replaces the cached copy
    assert again.data.tree == ["src/app.py"]


def test_fetch_refuses_pull_requests_and_bad_targets(tmp_path):
    run, _ = canned_gh({"pull_request": {"url": "x"}})
    with pytest.raises(ValueError, match="pull request"):
        fetch_triage_snapshot("o/r", 7, tmp_path, runner=run)
    for repo, n in (("o", 7), ("../r", 7), ("o/r", 0), ("o/r", True)):
        with pytest.raises(ValueError):
            fetch_triage_snapshot(repo, n, tmp_path, runner=run)
    assert not (tmp_path / "o__r").exists()


def test_gh_runner_only_gets(monkeypatch):
    seen = []

    def fake_run(argv, **kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=b"[]", stderr=b"")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert gh_runner("repos/o/r/labels", True) == b"[]"
    assert seen == [["gh", "api", "--method", "GET", "--paginate", "repos/o/r/labels"]]


# -- end to end (offline echo workers and judges) ----------------------------------------------

def verdict_json(votes: dict[int, str]) -> str:
    result = {"uphold": "pass", "reject": "fail", "unsure": "unsure"}
    return json.dumps({"verdicts": [
        {"finding_index": i, "overall": v, "criteria": [{"result": result[v], "reason": "r"}] * N_QUESTIONS}
        for i, v in votes.items()]})


@pytest.mark.slow
def test_offline_triage_job_end_to_end(tmp_path, tsnap):
    from hallmarked.orchestrator import Budgets, run_job
    from hallmarked.roster import Roster, WorkerSpec

    def spec(i):
        return WorkerSpec(id=i, provider="echo", model=f"echo-{i}")

    msgs = tmp_path / "msgs"
    msgs.mkdir()

    def write(name, text):
        (msgs / name).write_text(text, encoding="utf-8")
        return msgs / name

    w2_findings = [ref_finding(file="src/openminion/nope.py")]  # fabricated: w2 gets a second attempt
    files = {"w1": [write("w1", "Here is my triage:\n" + triage_json())],
             "w2": [write("w2a", triage_json(labels=["needs-triage"], findings=w2_findings)),
                    write("w2b", triage_json(duplicates=[{"issue": 1026, "reason": "completion prompt"}]))]}
    for j in ("j1", "j2"):
        files[f"{j}.w1.attempt1.chunk0"] = [write(f"{j}.w1", verdict_json({0: "uphold"}))]
        files[f"{j}.w2.attempt2.chunk0"] = [write(f"{j}.w2", verdict_json({0: "uphold"}))]
    priv, pub = generate_keypair()
    roster = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    res = run_job(tmp_path / "job", tsnap, roster, TRIAGE_RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, message_files=files)
    report = verify_bundle(res.bundle_root, pub)
    assert report.ok, report.failures
    assert res.status == "accepted"
    root = res.bundle_root
    job = json.loads((root / "job.json").read_text())
    assert job["kind"] == "triage" and job["rubric"]["kind"] == "triage"
    assert job["target"] == {"repo": "openminion/openminion", "issue": 1030, "head_sha": tsnap.head_sha}
    assert json.loads((root / "snapshot" / "triage.json").read_text()) == tsnap.data.model_dump(mode="json")
    assert (root / "snapshot" / "files" / PROBES).is_file()
    assert not (root / "snapshot" / "files" / "pyproject.toml").exists()  # only cited files are stored

    w2a = json.loads((root / "checks" / "w2.attempt1.json").read_text())
    assert [c["status"] for c in w2a["labels"]] == ["fabricated"]
    assert [c["status"] for c in w2a["findings"]] == ["fabricated"]
    feedback = json.loads((root / "feedback" / "w2.attempt2.json").read_text())["feedback"]
    assert "- label 0 (fabricated): label_exists:" in feedback
    spec_json = json.loads((tmp_path / "job" / "specs" / "w1.attempt1.json").read_text())
    assert spec_json["kind"] == "triage" and spec_json["triage_dir"] == str(FIXTURE)

    judging = json.loads((root / "judging.json").read_text())
    assert {(f["writer"], f["attempt"], f["outcome"]) for f in judging["findings"]} == {
        ("w1", 1, "upheld_by_judges"), ("w2", 2, "upheld_by_judges")}
    final = json.loads((root / "final_review.json").read_text())
    assert [t["review"] for t in final["triage"]] == ["w1.attempt1", "w2.attempt2"]
    assert final["triage"][1]["duplicates"] == [{"issue": 1026, "reason": "completion prompt"}]
    assert final["findings"][0]["found_by"] == ["w1", "w2"]
    result = json.loads((root / "result.json").read_text())
    assert result["accepted_reviews"] == ["w1.attempt1", "w2.attempt2"]

    # a one-byte edit to the recorded label set breaks the bundle
    tri = root / "snapshot" / "triage.json"
    tri.write_bytes(tri.read_bytes().replace(b'"area:cli"', b'"area:clj"'))
    assert not verify_bundle(root, pub).ok


# -- worker, tools and orchestrator wiring (no processes) ---------------------------------------

def test_triage_agent_tools(tsnap):
    from hallmarked.triage import build_triage_tools
    built = build_triage_tools(tsnap)
    by = {t.tool_decl.name: t for t in built}
    assert set(by) == {"snapshot.read_issue", "snapshot.list_labels", "snapshot.list_issues",
                       "snapshot.list_files", "snapshot.read_file_lines"}
    assert all(t.tool_decl.min_scope == "READ_ONLY" and t.tool_decl.idempotent for t in built)
    assert by["snapshot.read_issue"]()["number"] == 1030
    assert "bug" in by["snapshot.list_labels"]()
    assert by["snapshot.list_files"](prefix="src/openminion/services") == [PROBES]


def test_worker_agent_arguments_for_triage(tmp_path):
    from hallmarked.triage import TRIAGE_MESSAGE
    from hallmarked.worker import WorkerSetupError, agent_arguments, build_message
    spec = {"job_dir": str(tmp_path), "worker": "w1", "attempt": 2, "provider": "echo", "model": "echo-w1",
            "kind": "triage", "triage_dir": str(FIXTURE), "head_sha": "x", "rubric_dir": str(TRIAGE_RUBRIC_DIR),
            "feedback": "fix label 0"}
    args = agent_arguments(spec)
    assert args["instructions"] == (TRIAGE_RUBRIC_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert args["message"] == f"{TRIAGE_MESSAGE}\n\nfix label 0"
    assert len(args["tools"]) == 5
    assert build_message(None, None).startswith("Use the hallmarked-code-review skill")
    with pytest.raises(WorkerSetupError):
        agent_arguments(dict(spec, kind="release-notes"))


def test_run_job_refuses_snapshot_rubric_mismatch(tmp_path, snap, tsnap):
    from conftest import RUBRIC_DIR
    from hallmarked.orchestrator import Budgets, run_job
    from hallmarked.roster import Roster, WorkerSpec
    roster = Roster(workers=[WorkerSpec(id="w1", provider="echo", model="echo-a")],
                    judges=[WorkerSpec(id="j1", provider="echo", model="echo-b")])
    for i, (s, r) in enumerate(((tsnap, RUBRIC_DIR), (snap, TRIAGE_RUBRIC_DIR))):
        with pytest.raises(ValueError, match="triage"):
            run_job(tmp_path / f"job{i}", s, roster, r, Budgets(), allow_echo=True)
        assert not (tmp_path / f"job{i}" / "bundle").exists()
    with pytest.raises(ValueError, match="kind"):
        run_job(tmp_path / "job3", snap, roster, RUBRIC_DIR, Budgets(), allow_echo=True, job_extra={"kind": "triage"})


def test_build_feedback_lists_triage_failures(tsnap, trubric, snap, rubric):
    from conftest import review_with
    from hallmarked.orchestrator import build_feedback
    c = check_triage(triage_json(labels=["needs-triage"], duplicates=[{"issue": 99999, "reason": "r"}], reply=""),
                     tsnap, tsnap.data, trubric)
    text = build_feedback(c)
    assert "- label 0 (fabricated): label_exists: label 'needs-triage' is not in the repository's label set" in text
    assert "- duplicate 0 (fabricated): issue_exists:" in text
    assert "- reply 0 (unsupported): reply_not_empty: reply draft is empty" in text
    code = check_review(review_with(file="missing.py"), snap, rubric)
    assert build_feedback(code) == ("Your previous review failed these mechanical checks:\n"
                                    "- finding 0 (fabricated): file_exists: missing.py is not in the head tree\n"
                                    "- result: 0 finding(s) passed, 1 fabricated, 0 unsupported; "
                                    "the review is not mechanically acceptable")


# -- CLI ---------------------------------------------------------------------------------------------

CLI_ROSTER = ("workers:\n  - {id: w1, provider: echo, model: echo-a}\n"
              "judges:\n  - {id: j1, provider: echo, model: echo-j1}\n  - {id: j2, provider: echo, model: echo-j2}\n")


def test_parse_issue_target():
    from hallmarked.triage import parse_issue_target
    assert parse_issue_target("openminion/openminion#1030") == ("openminion/openminion", 1030)
    for bad in ("openminion#1", "o/r#0", "o/r", "../r#1", "o/r#1 "):
        with pytest.raises(ValueError):
            parse_issue_target(bad)


def test_triage_cli_usage_errors(tmp_path):
    from typer.testing import CliRunner
    from hallmarked.cli import app
    runner = CliRunner()
    roster = tmp_path / "roster.yaml"
    roster.write_text(CLI_ROSTER, encoding="utf-8")
    base = ["triage", "--roster", str(roster), "--out", str(tmp_path / "job"), "--rubric", str(TRIAGE_RUBRIC_DIR)]
    for extra, text in (([], "exactly one"),
                        (["--issue", "o/r#1", "--snapshot", str(FIXTURE)], "exactly one"),
                        (["--snapshot", str(FIXTURE), "--cache", str(tmp_path)], "--cache"),
                        (["--snapshot", str(FIXTURE), "--message-file", "w1=x"], "--allow-echo")):
        res = runner.invoke(app, base + extra)
        assert res.exit_code == 2 and text in res.output, res.output
    res = runner.invoke(app, base[:-1] + [str(ROOT / "rubrics" / "code-review"), "--snapshot", str(FIXTURE)])
    assert res.exit_code == 2 and "kind: triage" in res.output, res.output
    assert not (tmp_path / "job").exists()


@pytest.mark.slow
def test_triage_cli_offline_run_verifies(tmp_path):
    from typer.testing import CliRunner
    from hallmarked.cli import app
    runner = CliRunner()
    keys = tmp_path / "keys"
    assert runner.invoke(app, ["keygen", "--out", str(keys)]).exit_code == 0
    roster = tmp_path / "roster.yaml"
    roster.write_text(CLI_ROSTER, encoding="utf-8")
    msg = tmp_path / "w1.txt"
    msg.write_text(triage_json(), encoding="utf-8")
    verdicts = {}
    for j in ("j1", "j2"):
        verdicts[j] = tmp_path / f"{j}.txt"
        verdicts[j].write_text(verdict_json({0: "uphold"}), encoding="utf-8")
    out = tmp_path / "job"
    res = runner.invoke(app, ["triage", "--snapshot", str(FIXTURE), "--roster", str(roster),
                              "--rubric", str(TRIAGE_RUBRIC_DIR), "--out", str(out),
                              "--key", str(keys / "hallmarked.key"), "--allow-echo", "--message-file", f"w1={msg}",
                              "--judge-message-file", f"j1.w1.attempt1.chunk0={verdicts['j1']}",
                              "--judge-message-file", f"j2.w1.attempt1.chunk0={verdicts['j2']}"])
    assert res.exit_code == 0, res.output
    assert "job status: accepted [offline]" in res.output.splitlines()
    done = subprocess.run([sys.executable, "-m", "hallmarked.cli", "verify", str(out / "bundle"),
                           "--public-key", str(keys / "hallmarked.pub")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_reputation_counts_triage_items_in_the_fabricated_share(tmp_path, tsnap, trubric):
    from hallmarked.reputation import _worker_facts
    root, _ = triage_bundle(tmp_path / "b", tsnap, trubric, triage_json(labels=["needs-triage"]))
    (facts,) = _worker_facts(root, {"roster": {"workers": [{"id": "w1", "model": "m"}], "judges": []}})
    assert (facts.findings, facts.fabricated) == (3, 1)  # one finding, one label, one duplicate
