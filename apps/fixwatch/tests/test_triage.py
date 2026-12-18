import pytest

from fixwatch.summarize import load_facts
from fixwatch.triage import (Audit, check_audit, decision, load_checklist, judge, make_approval, memory_key,
                             note_line, refuse, replay)

N = 384
FACTS = load_facts()
TODO = load_checklist(N)
NOTE = "- #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11"


def audit(**change) -> Audit:
    f = FACTS[N]
    return Audit(**{"issue": N, "first_wheel": f["first_wheel"], "fix_prs": f["accepted_fix"], "bug_control": f["bug_control"],
                       **{s: TODO[s] for s in ("covered", "partial", "gap", "hold")}, "can_close": False,
                       "next_item": next(iter(TODO["gaps"]))} | change)


def test_true_evidence_passes_and_each_wrong_field_is_named():
    assert check_audit(audit(), FACTS[N], TODO) == []
    wrong = {"issue": 1, "first_wheel": "0.1.13", "fix_prs": [406], "bug_control": "0.1.9", "covered": 99, "partial": 99,
             "gap": 99, "hold": 99, "can_close": True, "next_item": 1}  # item 1 is partial, not a gap
    assert set(wrong) == set(Audit.model_fields)
    for field, value in wrong.items():
        bad = check_audit(audit(**{field: value}), FACTS[N], TODO)
        assert len(bad) == 1 and bad[0].startswith(field), field


def test_no_open_gap_means_next_item_zero():
    todo = TODO | {"gaps": {}}
    assert check_audit(audit(next_item=0), FACTS[N], todo) == []
    assert check_audit(audit(next_item=3), FACTS[N], todo)


def test_decision_needs_exactly_one_answer():
    assert decision("openminion: KEEP_OPEN, 5 gaps") == "KEEP_OPEN"
    assert decision("KEEP_OPEN or CAN_CLOSE") is None
    assert decision("keep it") is None


def test_note_line():
    assert note_line(f"openminion: {NOTE}\n", N) == NOTE
    assert note_line("- #3840: x", N) == ""


WEEKLY = {"kind": "every", "hours": 168}


@pytest.mark.parametrize("name,args,ok", [
    ("transfer_to_auditor", {"message": "x"}, True),
    ("memory.write", {"key": memory_key(N), "content": NOTE}, True),
    ("memory.write", {"key": "fact:other", "content": NOTE}, False),
    ("memory.write", {"key": memory_key(N), "content": NOTE.replace("0.1.12", "0.1.13")}, False),
    ("memory.write", {"key": memory_key(N), "content": ""}, False),
    ("task.schedule", {"schedule": WEEKLY, "instruction": "run triage --issue 384"}, True),
    ("task.schedule", {"schedule": {"kind": "every", "hours": 1}, "instruction": "run triage --issue 384"}, False),
    ("task.schedule", {"schedule": WEEKLY, "instruction": "run triage --issue 474"}, False),
    ("exec.run", {"command": "x"}, False),
])
def test_side_effects_are_checked_before_approval(name, args, ok):
    assert (refuse(name, args, N, FACTS) is None) is ok
    log = []
    assert make_approval(N, FACTS, True, log)(name, args, "id") is ok  # --auto-approve never skips the fact check
    assert log[0]["allowed"] is ok


def test_human_no_is_respected(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert not make_approval(N, FACTS, False, [])("memory.write", {"key": memory_key(N), "content": NOTE}, "id")


def test_replay_reaches_the_recorded_status_without_a_model(tmp_path, monkeypatch):
    import json

    from fixwatch import triage
    assert replay(say=lambda m: None)  # the committed runs
    run = next(r for r in map(json.loads, triage.RUNS.read_text(encoding="utf-8").splitlines())
               if r["kind"] == "triage" and r["status"] == "ACCEPTED")
    assert judge(run, FACTS) == []
    assert "the policy gives KEEP_OPEN" in judge(run | {"decision": "CAN_CLOSE"}, FACTS)[0]
    assert judge(run | {"note": run["note"].replace("first wheel 0.1", "first wheel 0.2")}, FACTS)
    assert judge(run | {"tools_completed": []}, FACTS) == ["memory.write did not complete", "task.schedule did not complete"]
    assert judge({k: v for k, v in run.items() if k != "audit"}, FACTS) == ["the lead got no typed audit"]
    monkeypatch.setattr(triage, "RUNS", tmp_path / "runs.jsonl")
    triage.RUNS.write_text(json.dumps(run | {"status": "REJECTED"}) + "\n", encoding="utf-8")
    assert not replay(say=lambda m: None)  # a record whose status the checks do not give
    monkeypatch.setattr(triage, "LOG", tmp_path)
    triage.save({"issue": 1, "status": "REJECTED", "reasons": ["x"]}, "1.json", lambda m: None)
    assert len(triage.RUNS.read_text(encoding="utf-8").splitlines()) == 2  # rejected runs are kept too
