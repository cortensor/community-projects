"""Offline summarizer tests: the model is mocked, no Ollama, no network."""
import json

import pytest

from fixwatch import summarize as sm

FACTS = {
    483: {"issue": 483, "verdict": "FIXED", "first_wheel": "0.1.24", "accepted_fix": [505, 816],
          "bug_control": "0.1.22 to 0.1.23", "bug_versions": ["0.1.22", "0.1.23"],
          "published_verification": None, "held": None},
    557: {"issue": 557, "verdict": "FIXED", "first_wheel": "0.1.17", "accepted_fix": [558],
          "bug_control": "0.1.16", "bug_versions": ["0.1.16"], "published_verification": None, "held": None},
    490: {"issue": 490, "verdict": "FIXED", "first_wheel": "0.1.18", "accepted_fix": [512],
          "bug_control": "0.1.17", "bug_versions": ["0.1.17"],
          "published_verification": {"versions": ["0.1.19"]}, "held": None},
    474: {"issue": 474, "verdict": "FIXED", "first_wheel": "0.1.25", "accepted_fix": [500],
          "bug_control": "0.1.24", "bug_versions": ["0.1.24"], "published_verification": None, "held": "kept open"},
}
WANT = sm.targets(FACTS)
GOOD = ("# Fixes shipped but not yet verified in the thread\n\nOne line per issue.\n"
        "- #483: first wheel 0.1.24; accepted fix #505 + #816; BUG on 0.1.22 to 0.1.23\n"
        "- #557: first wheel 0.1.17; accepted fix #558; BUG on 0.1.16\n")


def test_targets_skip_verified_and_held_issues():
    assert WANT == [483, 557]


def test_validator_accepts_correct_draft():
    assert sm.validate(GOOD, FACTS, WANT) == []


@pytest.mark.parametrize("bad, why", [
    (GOOD.replace("first wheel 0.1.17", "first wheel 0.1.19"), "version 0.1.19"),  # invented version
    (GOOD.replace("#558", "#559"), "#559 is not the accepted fix"),  # invented PR
    (GOOD + "- #999: first wheel 0.1.17; accepted fix #558\n", "#999 is not one of"),  # invented issue
    (GOOD + "- #490: first wheel 0.1.18; accepted fix #512\n", "#490 is not one of"),  # verified, not a target
    (GOOD.replace("- #557: first wheel 0.1.17; accepted fix #558; BUG on 0.1.16\n", ""), "#557 missing"),
    (GOOD + "- #557: first wheel 0.1.17; accepted fix #558\n", "appears 2 times"),
    (GOOD.replace("One line per issue.", "Checked across 0.1.99."), "version 0.1.99 is in no result"),
    (GOOD.replace("first wheel 0.1.24", "first wheel 0.1.23"), "first wheel 0.1.24 missing"),  # swapped facts
    (GOOD.replace("BUG on 0.1.22 to 0.1.23", "BUG on 0.1.24"), "0.1.24 is not a BUG version"),  # bug on the fixed wheel
    (GOOD.replace("first wheel 0.1.24;", "first wheel 0.1.24 (also fixed in 0.1.22);"), "0.1.22 is not #483's first wheel"),
    (GOOD.replace("#505 + #816", "#505"), "accepted fix #816 missing"),  # dropped PR
    (GOOD.replace("; BUG on 0.1.16", ""), "BUG control 0.1.16 missing"),  # dropped control
    (GOOD.replace("- #557: first wheel", "Issue 557: first wheel"), "line format"),
    (GOOD.replace("- #557:", "- [#557](https://github.com/OpenMinion/openminion/issues/557):"), "line format"),
    (GOOD + "- #474: first wheel 0.1.25; accepted fix #500; BUG on 0.1.24\n", "#474 is not one of"),  # held
])
def test_validator_rejects_invented_facts(bad, why):
    assert any(why in r for r in sm.validate(bad, FACTS, WANT))


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "ROOT", tmp_path)
    monkeypatch.setattr(sm, "DRAFTS", tmp_path / "drafts")
    monkeypatch.setattr(sm, "LOG", tmp_path / "log.json")
    monkeypatch.setattr(sm, "load_facts", lambda: FACTS)
    shown, answers = [], []
    monkeypatch.setattr("builtins.print", lambda *a, **k: shown.append(" ".join(map(str, a))))
    monkeypatch.setattr("builtins.input", lambda _: answers.pop(0))
    return tmp_path, shown, answers


def test_approval_shows_text_and_hash_and_gates_the_write(env):
    tmp, shown, answers = env
    approvals = []
    approve = sm.make_approval(False, approvals)
    answers += ["n", "y"]
    args = {"path": sm.DRAFT, "text": GOOD}
    assert not approve("write_draft", args, "a")
    assert GOOD in shown[0] and sm.sha(GOOD) in shown[0]
    assert approve("write_draft", args, "b")
    assert [a["allowed"] for a in approvals] == [False, True] and approvals[1]["by"] == "human"
    assert not approve("write_draft", {"path": "../../etc/x.py", "text": GOOD}, "c")  # denied without asking
    assert answers == []


def test_auto_approval_is_logged_as_auto(env):
    approvals = []
    assert sm.make_approval(True, approvals)("write_draft", {"path": sm.DRAFT, "text": GOOD}, "a")
    assert approvals == [{"sha256": sm.sha(GOOD), "by": "auto", "allowed": True}]


class FakeAgent:
    """Stands in for openminion.Agent: calls the tools like the model would, through the approval gate."""
    draft = GOOD

    def __init__(self, *, tools, **kw):
        self.tools = {t.__name__: t for t in tools}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def run(self, message, *, approval_callback, timeout_seconds):
        page = self.tools["list_issues"](filter="unverified")
        assert [r["issue"] for r in page["issues"]] == WANT and page["next_offset"] is None
        args = {"path": sm.DRAFT, "text": self.draft}
        if approval_callback("write_draft", args, "x"):
            self.tools["write_draft"](**args)
        return type("R", (), {"text": "done", "stats": {"input_tokens": 10, "output_tokens": 5, "llm_calls": 2}})()


def test_run_accepts_a_correct_draft(env, monkeypatch):
    tmp, shown, answers = env
    monkeypatch.setattr(sm, "Agent", FakeAgent)
    rec = sm.summarize(auto_approve=True)
    assert rec["status"] == "ACCEPTED" and rec["usage"]["input_tokens"] == 10 and rec["usage"]["llm_calls"] == 2
    assert (tmp / "drafts" / "maintainer_digest.md").read_text(encoding="utf-8") == GOOD
    assert json.loads((tmp / "log.json").read_text())["approvals"][0]["by"] == "auto"


def test_run_rejects_an_invented_pr_and_moves_the_draft(env, monkeypatch):
    tmp, shown, answers = env
    monkeypatch.setattr(sm, "Agent", type("Bad", (FakeAgent,), {"draft": GOOD.replace("#816", "#817")}))
    rec = sm.summarize(auto_approve=True)
    assert rec["status"] == "REJECTED" and any("#817" in r for r in rec["reasons"])
    assert not (tmp / "drafts" / "maintainer_digest.md").exists()
    assert (tmp / "drafts" / "maintainer_digest.rejected.md").exists()


def test_rejected_run_keeps_the_last_good_digest(env, monkeypatch):
    tmp, shown, answers = env
    (tmp / "drafts").mkdir()
    (tmp / "drafts" / "maintainer_digest.md").write_text(GOOD, encoding="utf-8")
    monkeypatch.setattr(sm, "Agent", type("Bad", (FakeAgent,), {"draft": GOOD.replace("#816", "#817")}))
    assert sm.summarize(auto_approve=True)["status"] == "REJECTED"
    assert (tmp / "drafts" / "maintainer_digest.md").read_text(encoding="utf-8") == GOOD


def test_write_draft_checks_before_writing_and_takes_only_the_digest_name(env):
    tmp, shown, answers = env
    drafts = []
    write_draft = sm.make_tools(FACTS, drafts, [])[2]
    assert "error" in write_draft(path="drafts/notes.md", text=GOOD) and not (tmp / "drafts").exists()
    assert not sm.make_approval(True, [])("write_draft", {"path": "drafts/notes.md", "text": GOOD}, "a")
    res = write_draft(path=sm.DRAFT, text=GOOD.replace("#558", "#559"))
    assert res["reasons"] and res["written"] == "drafts/maintainer_digest.rejected.md"
    assert not (tmp / "drafts" / "maintainer_digest.md").exists()
    assert "reasons" not in write_draft(path=sm.DRAFT, text=GOOD)
    assert (tmp / "drafts" / "maintainer_digest.md").read_text(encoding="utf-8") == GOOD


def test_committed_digest_passes_the_checker():
    facts = sm.load_facts()
    want = sm.targets(facts)
    log = json.loads(sm.LOG.read_text(encoding="utf-8"))
    if log["issues"] != want:  # the results changed after the last summarize run
        pytest.skip(f"digest predates the current results ({len(log['issues'])} vs {len(want)} targets): "
                    "re-run `fixwatch summarize`")
    text = (sm.ROOT / sm.DRAFT).read_text(encoding="utf-8")
    assert log["status"] == "ACCEPTED" and log["draft_sha256"] == sm.sha(text)
    assert sm.validate(text, facts, want) == []


def test_unverified_count_matches_thread_evidence():
    ev = json.loads((sm.DATA / "thread_evidence.json").read_text(encoding="utf-8"))
    facts = sm.load_facts()
    assert sm.targets(facts) == sorted(n for n in facts if not ev[str(n)].get("published_verification")
                                       and not ev[str(n)].get("held"))
    assert len(sm.targets(facts)) == 36


def test_denied_approval_writes_nothing(env, monkeypatch):
    tmp, shown, answers = env
    monkeypatch.setattr(sm, "Agent", FakeAgent)
    answers.append("n")
    rec = sm.summarize(auto_approve=False)
    assert rec["status"] == "NO_DRAFT" and not (tmp / "drafts").exists()


def test_doctor_summary_is_compact_and_scrubbed():
    from fixwatch import doctor
    payload = {"summary": {"status": "ok", "counts": {"ok": 1, "warn": 1, "fail": 0}},
               "checks": [{"id": "a", "status": "ok", "message": "fine"},
                          {"id": "b", "status": "warn", "message": f"missing {doctor.HOME}\\x"}]}
    rec = doctor.compact(payload)
    assert rec["counts"]["warn"] == 1 and [c["id"] for c in rec["not_ok"]] == ["b"]
    assert doctor.HOME not in doctor.scrub(json.dumps(rec)) and doctor.HOME not in doctor.scrub(rec["not_ok"][0]["message"])


def test_list_issues_pages_under_the_sdk_list_cap():
    facts = {n: dict(FACTS[483], issue=n) for n in range(100, 136)}
    _, list_issues, _ = sm.make_tools(facts, [], [])
    seen, off = [], 0
    while off is not None:
        page = list_issues(filter="unverified", offset=off)
        assert len(page["issues"]) <= sm.PAGE < 16 and page["total"] == 36
        seen += [r["issue"] for r in page["issues"]]
        off = page["next_offset"]
    assert seen == sorted(facts)
