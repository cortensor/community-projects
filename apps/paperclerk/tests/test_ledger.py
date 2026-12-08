from pathlib import Path

from paperclerk.ledger import Ledger, normalize_category, sender_key


def test_sender_key_uses_mail_domain():
    assert sender_key("Hanbit City Water <billing@hanbitwater.example>") == "hanbitwater.example"


def test_normalize_category():
    assert normalize_category("Bill") == "bill"
    assert normalize_category("utility bill") == "bill"
    assert normalize_category("weird") == "other"


def test_history_counts_only_verified(tmp_path: Path):
    ledger = Ledger(tmp_path)
    ledger.record_document("a", {"file": "a", "status": "verified",
                                 "card": {"sender": "x <b@water.example>", "category": "bill"}})
    ledger.record_document("b", {"file": "b", "status": "needs_review",
                                 "card": {"sender": "x <b@water.example>", "category": "bill"}})
    ledger.save()
    again = Ledger(tmp_path)
    assert again.known("a") and again.known("b")
    assert "Seen 1 verified" in again.sender_history("billing@water.example")
