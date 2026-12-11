import json

from conftest import review_with
from hallmarked.bundle import BundleWriter
from hallmarked.checks import check_review
from hallmarked.models import parse_review
from hallmarked.reply import extract_review_text, record_reply
from hallmarked.signing import generate_keypair
from hallmarked.verify import verify_bundle


def test_prefix_stripped():
    review = review_with()
    assert extract_review_text("openminion: " + review) == review


def test_only_one_prefix_stripped_and_custom_agent_name():
    review = review_with()
    assert extract_review_text("bot: " + review, agent_name="bot") == review
    twice = "openminion: openminion: " + review
    assert extract_review_text(twice) == review  # inner prefix is prose before the JSON


def test_prose_before_and_after_json():
    review = review_with()
    reply = f"Here is my review:\n{review}\nHope that helps {{really}}."
    assert extract_review_text(reply) == review


def test_review_object_chosen_by_key_over_draft():
    review = review_with()
    reply = f'draft: {json.dumps({"draft": 1})} final: {review}'
    assert extract_review_text(reply) == review


def test_braces_inside_strings_are_balanced():
    review = json.dumps({"summary": "uses } and { in text", "no_issues_found": True, "findings": []})
    assert extract_review_text(f"ok {review} done") == review


def test_top_level_list_returned_unchanged():
    reply = '[{"no_issues_found": true}]'
    assert extract_review_text(reply) == reply


def test_no_json_returned_unchanged():
    reply = "I found nothing to say."
    assert extract_review_text(reply) == reply


def test_single_object_without_key_returned_unchanged():
    reply = '{"draft": 1}'
    assert extract_review_text(reply) == reply


def test_record_reply_orders_records_and_content(tmp_path, snap, rubric):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    review = review_with()
    reply = "openminion: " + review
    digest = record_reply(w, "w1", 1, reply, extract_review_text(reply))
    lines = [json.loads(x) for x in (tmp_path / "b" / "ledger.jsonl").read_text().splitlines()]
    kinds = [(r["kind"], r.get("path")) for r in lines]
    assert kinds[-2:] == [("record_added", "replies/w1.attempt1.json"),
                          ("review_sealed", "reviews/w1.attempt1.json")]
    rec = json.loads((tmp_path / "b" / "replies" / "w1.attempt1.json").read_text())
    assert rec == {"raw": reply, "extracted": True}
    assert (tmp_path / "b" / "reviews" / "w1.attempt1.json").read_text() == review
    assert len(digest) == 64


def test_record_reply_not_extracted_flag(tmp_path, rubric):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    review = review_with()
    record_reply(w, "w1", 1, review + "\n", review)
    rec = json.loads((tmp_path / "b" / "replies" / "w1.attempt1.json").read_text())
    assert rec["extracted"] is False


def test_bundle_with_extracted_reply_verifies(tmp_path, snap, rubric):
    private_raw, public_raw = generate_keypair()
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    w.add_snapshot(snap)
    reply = "openminion: Sure!\n" + review_with() + "\nBye."
    text = extract_review_text(reply)
    assert text != reply
    record_reply(w, "w1", 1, reply, text)
    review, _ = parse_review(text)
    w.add_check("w1", 1, check_review(text, snap, rubric), review, snap)
    w.close(private_raw)
    assert verify_bundle(tmp_path / "b", public_raw).ok


def _extracted_flag(tmp_path, rubric, reply):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    record_reply(w, "w1", 1, reply, extract_review_text(reply))
    return json.loads((tmp_path / "b" / "replies" / "w1.attempt1.json").read_text())["extracted"]


def test_extracted_flag_ignores_surrounding_whitespace(tmp_path, rubric):
    review = review_with()
    assert _extracted_flag(tmp_path, rubric, review + "\n") is False


def test_extracted_flag_ignores_leading_whitespace(tmp_path, rubric):
    review = review_with()
    assert _extracted_flag(tmp_path, rubric, "  " + review) is False


def test_extracted_flag_true_when_prefix_removed(tmp_path, rubric):
    assert _extracted_flag(tmp_path, rubric, "openminion: " + review_with()) is True


def test_extract_json_text_by_key_picks_verdicts_object():
    from hallmarked.reply import extract_json_text
    verdicts = json.dumps({"verdicts": [{"index": 0, "overall": "uphold"}]})
    reply = f'openminion: thinking {json.dumps({"draft": 1})} final {verdicts} bye'
    assert extract_json_text(reply, "verdicts") == verdicts
    assert extract_json_text(reply, "absent") == reply[len("openminion: "):]
    assert extract_json_text("bot: " + verdicts, "verdicts", "bot") == verdicts
