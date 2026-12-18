import json
from pathlib import Path

import pytest

from replay import replay


def capture():
    file = Path(__file__).parents[1] / "examples" / "issue-1236.json"
    return json.loads(file.read_text(encoding="utf-8"))


def test_live_capture_is_replayable():
    assert replay(capture()).verdict == "GO"


@pytest.mark.parametrize("field", ["assignee", "wrong_issue", "truncated", "failed", "fallback", "counts"])
def test_replay_rejects_inconsistent_evidence(field):
    record = capture()
    if field == "assignee":
        record["issue"]["assignees"] = ["reviewer"]
    elif field == "wrong_issue":
        record["issue"]["issue_number"] += 1
    elif field == "truncated":
        record["raw_llm_reply"] = record["raw_llm_reply"][:20]
    elif field == "failed":
        record["runtime"]["turns"][-1]["run_state"] = "failed"
    elif field == "fallback":
        record["verdict_source"] = "RULE_FALLBACK"
    else:
        record["verification"]["rule_comments"] += 1
    with pytest.raises(ValueError):
        replay(record)


@pytest.mark.parametrize("section,key", [
    ("issue", "attempt_claim_count"),
    ("verification", "rule_competition_signals"),
    ("runtime", "attempts"),
])
def test_boolean_cannot_substitute_for_count(section, key):
    data = capture()
    data[section][key] = bool(data[section][key])
    with pytest.raises(ValueError):
        replay(data)


@pytest.mark.parametrize("payload,hint", [
    ({"queue": [], "manual_review": []}, "--save"),
    ({"issue": "private text"}, "--details"),
    (None, "--details"),
])
def test_replay_cli_guides_recovery_without_dumping_input(tmp_path, capsys, payload, hint):
    from replay import main

    path = tmp_path / "history.json"
    path.write_text(json.dumps(payload), encoding="utf8")
    with pytest.raises(SystemExit) as exc:
        main([str(path)])
    output = capsys.readouterr()
    assert exc.value.code == 2 and not output.out
    assert path.name in output.err and hint in output.err
    assert "private text" not in output.err and "Traceback" not in output.err
