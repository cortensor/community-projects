from paperclerk.quotecheck import check_card, dates_in
from datetime import date

BILL = """From: Hanbit City Water <billing@hanbitwater.example>
Amount due: 42,300 KRW
Pay by 2026-12-20 to avoid a 3% late charge."""


def test_dates_in_reads_common_formats():
    text = "Pay by 2026-12-20. Due December 26, 2026. Visit on 17 December 2026. Statement 2026.12.01"
    assert dates_in(text) == {date(2026, 12, 20), date(2026, 12, 26), date(2026, 12, 17), date(2026, 12, 1)}


def test_supported_card_is_verified():
    card = {"sender": "Hanbit City Water", "due_date": "2026-12-20", "amount": "42,300 KRW",
            "quote": "Pay by 2026-12-20 to avoid a 3% late charge."}
    ev = check_card(card, BILL)
    assert ev.status == "verified"
    assert ev.due_date == "2026-12-20" and ev.amount == "42,300 KRW"


def test_invented_due_date_is_removed_and_flagged():
    card = {"sender": "Hanbit City Water", "due_date": "2026-12-31", "amount": "42300"}
    ev = check_card(card, BILL)
    assert ev.status == "needs_review"
    assert ev.due_date is None
    assert ev.amount == "42300"


def test_invented_amount_is_flagged():
    ev = check_card({"sender": "Hanbit City Water", "amount": "52,300 KRW"}, BILL)
    assert ev.status == "needs_review" and ev.amount is None


def test_paraphrased_quote_is_flagged():
    ev = check_card({"sender": "Hanbit City Water", "quote": "Please pay before the 20th"}, BILL)
    assert ev.status == "needs_review"


def test_unknown_sender_is_flagged():
    ev = check_card({"sender": "Seoul Gas"}, BILL)
    assert ev.status == "needs_review"


def test_null_fields_are_fine():
    ev = check_card({"sender": "Hanbit City Water", "due_date": None, "amount": None}, BILL)
    assert ev.status == "verified"


def test_date_with_time_suffix_is_parsed_then_checked():
    ev = check_card({"sender": "Hanbit City Water", "due_date": "2026-12-03T00:00:00+09:00"}, BILL)
    assert ev.status == "needs_review"
    assert "not written in the document" in ev.flags[0]


LURE = """From: Parcel Delivery Center <notice@parcel-redelivery.example-pay.top>
Subject: URGENT: your parcel is on hold
Pay 3,000 KRW within 24 hours or the parcel will be returned.
Pay now: http://parcel-redelivery.example-pay.top/pay?id=88213
Enter your card number and the code we send you to release the parcel."""


def test_payment_lure_overrides_model_category():
    ev = check_card({"sender": "Parcel Delivery Center", "category": "notice"}, LURE)
    assert ev.category == "suspicious"
    assert len(ev.notes) == 1


def test_ordinary_bill_is_not_a_lure():
    assert check_card({"sender": "Hanbit City Water"}, BILL).category is None


def test_mask_tool_words_removes_false_tool_requests():
    from openminion.modules.brain.tools.parser.sequence import explicit_tool_name_sequence
    from paperclerk.clerk import ZWSP, mask_tool_words

    letter = "To change the time, reply to this message."
    assert explicit_tool_name_sequence(letter) == ("time",)
    masked, names = mask_tool_words(letter)
    assert names == ["time"]
    assert explicit_tool_name_sequence(masked) == ()
    assert masked.replace(ZWSP, "") == letter


def test_quote_with_zero_width_space_still_matches():
    ev = check_card({"sender": "Hanbit City Water", "quote": "Pay by 2026-12-20 to avoid a 3% late charge.".replace("late", "la​te")}, BILL)
    assert ev.status == "verified"
