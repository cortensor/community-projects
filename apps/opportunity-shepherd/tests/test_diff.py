import json

from opportunity_shepherd.models import ShepherdReport
from opportunity_shepherd.tools import diff_items


def item(item_id: str, reward: float = 10, competition: int = 1):
    return {
        "id": item_id,
        "title": item_id,
        "platform": "test",
        "reward_usd": reward,
        "url": "",
        "deadline": "",
        "competition": competition,
        "status": "open",
        "notes": "",
    }


def test_diff_detects_new_changed_and_removed():
    previous = [item("a", 10, 1), item("b", 20, 2)]
    current = [item("a", 15, 1), item("c", 30, 3)]
    result = diff_items(current, previous)
    assert [x["id"] for x in result["new_items"]] == ["c"]
    assert result["removed_ids"] == ["b"]
    assert result["changed_items"][0]["id"] == "a"
    assert result["changed_items"][0]["fields"]["reward_usd"] == {"before": 10, "after": 15}


def test_diff_ignores_url_changes():
    before = item("a")
    after = dict(item("a"), url="https://example.invalid/new")
    result = diff_items([after], [before])
    assert result["changed_items"] == []


def test_report_accepts_small_model_camel_case_json():
    payload = {
        "memoryRecall": "memory",
        "newItems": [],
        "changedItems": [],
        "topOpportunityId": "a",
        "recommendedAction": "review a",
        "humanApprovalRequired": True,
        "actionDraft": "review a",
        "memoryNotes": "memory",
    }
    report = ShepherdReport.model_validate_json(json.dumps(payload))
    assert report.memory_recall == "memory"
    assert report.top_opportunity_id == "a"
    assert report.human_approval_required is True


def test_report_still_accepts_snake_case_json():
    payload = {
        "memory_recall": "memory",
        "new_items": [],
        "changed_items": [],
        "top_opportunity_id": "a",
        "recommended_action": "review a",
        "human_approval_required": True,
        "action_draft": "review a",
        "memory_notes": "memory",
    }
    report = ShepherdReport.model_validate_json(json.dumps(payload))
    assert report.memory_recall == "memory"
    assert report.top_opportunity_id == "a"
