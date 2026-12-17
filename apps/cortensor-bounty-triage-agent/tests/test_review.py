"""The offline review must stay in sync with the captures it displays."""
import json
from pathlib import Path

import pytest

import review


def test_review_matches_captures():
    html = review.render_review()
    assert (review.ROOT / "review.html").read_text(encoding="utf-8") == html
    assert html.count("<article ") == 3
    assert html.count("<details>") == 3
    assert html.count("<li>") == 4
    assert "<script" not in html
    for number in review.CASES:
        record = json.loads((review.ROOT / f"issue-{number}.json").read_text(encoding="utf-8"))
        assert record["runtime"]["turns"][-1]["run_id"] in html


@pytest.mark.parametrize("invalid", ["identity", "reply"])
def test_review_rejects_mismatched_capture(monkeypatch, tmp_path, invalid):
    name = "issue-1236.json" if invalid == "identity" else "issue-1218.json"
    record = json.loads((review.ROOT / name).read_text(encoding="utf-8"))
    if invalid == "reply":
        record["raw_llm_reply"] = "{}"
    (tmp_path / "issue-1218.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(review, "ROOT", tmp_path)
    with pytest.raises(ValueError):
        review.render_review()
