"""The checks code makes on a model's reading of a staff message. No model, no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from examples.farmhand.reading import (
    Event,
    ReportDraft,
    describe,
    differences,
    load_fixtures,
    numbers_in,
    problems,
    read_draft,
    ungrounded,
)


def draft(*events: dict) -> ReportDraft:
    return ReportDraft(events=[Event(**e) for e in events])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 birds die for pen 3, we use 4 bag feed, sell 20 crate 4800 each", {12, 3, 4, 20, 4800}),
        ("Alhaji Musa paid 40,000 for his eggs", {40000}),
        ("Sold 30 crates to Chinedu at 4.9k, paid in full", {30, 4900}),
        ("Mama Tunde don pay 50k", {50000}),
        ("N4800 per crate, ₦5,200 for the big ones, #4500 for small", {4800, 5200, 4500}),
        ("pen3: 2 dead", {3, 2}),
        ("Two birds die for pen one, we use three bag feed", {2, 1, 3}),
        ("twenty five crates at four thousand eight hundred", {25, 4800}),
        ("two hundred and fifty birds, one thousand two hundred crates", {250, 1200}),
        ("We sell a crate to neighbour 5000", {1, 5000}),
        ("3 kg of grit and 5 men came", {3, 5}),  # "k" and "m" count only as a suffix on their own
        ("pen two five birds die, twenty thirty", {2, 5, 20, 30}),  # words in a row that do not join
        ("good morning oga", set()),
    ],
)
def test_numbers_are_found_in_a_message(text, expected):
    assert numbers_in(text) == expected


def test_a_number_the_message_does_not_contain_is_named():
    text = "We don sell 18 crate, 4,600 per crate, cash"
    good = draft({"kind": "sale", "crates": 18, "unit_price": 4600, "paid": True})
    bad = draft({"kind": "sale", "crates": 18, "unit_price": 4800, "paid": True})
    assert ungrounded(good, text) == []
    assert ungrounded(bad, text) == ["sale unit_price 4800 is not in the message"]


def test_a_customer_the_message_does_not_name_is_named():
    text = "sold 12 crates at 5000 each"
    made_up = draft({"kind": "sale", "crates": 12, "unit_price": 5000, "customer": "Mama Tunde"})
    assert ungrounded(made_up, text) == ["sale customer 'Mama Tunde' is not in the message"]
    named = draft({"kind": "sale", "crates": 12, "unit_price": 5000, "customer": "mama tunde"})
    assert ungrounded(named, "MAMA TUNDE buy 12 crate, 5000 each") == []


@pytest.mark.parametrize(
    ("event", "problem"),
    [
        ({"kind": "mortality", "count": 3}, "mortality needs pen"),
        ({"kind": "mortality", "pen": 2}, "mortality needs count"),
        ({"kind": "feed"}, "feed needs bags"),
        ({"kind": "collection"}, "collection needs crates"),
        ({"kind": "sale", "crates": 5}, "sale needs unit_price"),
        ({"kind": "payment", "amount": 500}, "payment needs customer"),
        ({"kind": "payment", "customer": "Chinedu"}, "payment needs amount"),
        ({"kind": "feed", "bags": 0}, "feed bags must be more than 0"),
        ({"kind": "sale", "crates": 5, "unit_price": -1}, "sale unit_price must be more than 0"),
    ],
)
def test_a_reading_that_cannot_be_recorded_says_why(event, problem):
    assert problems(draft(event)) == [problem]


def test_a_complete_reading_has_no_problems():
    assert problems(draft(
        {"kind": "mortality", "pen": 3, "count": 12},
        {"kind": "feed", "bags": 4},
        {"kind": "sale", "crates": 20, "unit_price": 4800},
        {"kind": "payment", "customer": "Chinedu", "amount": 41600},
    )) == []


def test_two_readings_that_agree_have_no_differences_whatever_their_order():
    first = draft({"kind": "feed", "bags": 5}, {"kind": "mortality", "pen": 2, "count": 3})
    second = draft({"kind": "mortality", "pen": 2, "count": 3}, {"kind": "feed", "bags": 5})
    assert differences(first, second) == []


def test_a_sale_with_no_word_on_payment_agrees_with_one_read_as_paid():
    first = draft({"kind": "sale", "crates": 5, "unit_price": 5000})
    second = draft({"kind": "sale", "crates": 5, "unit_price": 5000, "paid": True})
    assert differences(first, second) == []


def test_two_readings_that_swap_pen_and_count_differ_field_by_field():
    first = draft({"kind": "mortality", "pen": 2, "count": 1})
    second = draft({"kind": "mortality", "pen": 1, "count": 2})
    assert differences(first, second) == [
        "mortality pen: first reading 2, second reading 1",
        "mortality count: first reading 1, second reading 2",
    ]


def test_readings_with_different_events_say_which():
    first = draft({"kind": "feed", "bags": 5})
    second = draft({"kind": "feed", "bags": 5}, {"kind": "mortality", "pen": 2, "count": 3})
    assert differences(first, second) == ["first reading has 1 event (feed), second has 2 (feed, mortality)"]


def test_a_reading_is_read_from_a_reply_with_words_around_it():
    reply = 'openminion: Here it is:\n```json\n{"events": [{"kind": "feed", "bags": "4", "pen": null}]}\n```'
    assert read_draft(reply) == draft({"kind": "feed", "bags": 4})
    assert read_draft('[{"kind": "feed", "bags": 4}]') == draft({"kind": "feed", "bags": 4})  # a bare list
    with pytest.raises(ValueError):
        read_draft("I could not read that.")


def test_a_reading_inside_openminions_answer_envelope_is_read():
    """oss-20b on Cortensor's Portal writes the arguments of OpenMinion's respond call as
    its visible reply. The reading is the answer inside."""
    feed = draft({"kind": "feed", "bags": 4})
    inside = json.dumps({"answer": json.dumps({"events": [{"kind": "feed", "bags": 4}]}), "freshness": "local_only"})
    assert read_draft(f"openminion: {inside}") == feed
    assert read_draft('{"answer": {"events": [{"kind": "feed", "bags": 4}]}, "freshness": "none"}') == feed
    assert read_draft(json.dumps({"answer": '[{"kind": "feed", "bags": 4}]'})) == feed
    assert read_draft('I think: {"events": [{"kind": "x"}]}. So: {"events": [{"kind": "feed", "bags": 4}]}') == feed


@pytest.mark.parametrize("reply", [
    '{"answer": "Four bags of feed were used.", "freshness": "none"}',
    '{"status": "ok"}',
    '{"event": {"kind": "feed", "bags": 4}}',
    '{"kind": "feed", "bags": 4}',
])
def test_an_object_without_a_list_of_events_is_not_a_report_that_states_nothing(reply):
    """The fault this guards against: the envelope, or any other object, taken for a
    reading with no events, so that a report with events in it is turned away as empty."""
    with pytest.raises(ValueError):
        read_draft(reply)


def test_a_reading_must_say_its_events_and_nothing_else_at_the_top():
    assert read_draft('{"events": []}') == ReportDraft(events=[])
    for other in ({}, {"answer": "x", "freshness": "none"}, {"events": [], "answer": "x"}):
        with pytest.raises(ValueError):
            ReportDraft.model_validate(other)
    # The lenient reader keeps the events and drops what else a model wrote beside them.
    assert read_draft('{"events": [{"kind": "feed", "bags": 4}], "note": "done"}') == draft({"kind": "feed", "bags": 4})


def test_an_event_is_described_in_a_line_a_person_can_check():
    assert describe(Event(kind="mortality", pen=3, count=12)) == "12 birds died in pen 3"
    assert describe(Event(kind="mortality", pen=4, count=1)) == "1 bird died in pen 4"
    assert describe(Event(kind="feed", bags=4)) == "4 bags of feed used"
    assert describe(Event(kind="feed", bags=1, pen=2)) == "1 bag of feed used in pen 2"
    assert describe(Event(kind="collection", crates=58, pen=1)) == "58 crates collected in pen 1"
    assert describe(Event(kind="sale", crates=20, unit_price=4800)) == "20 crates sold at ₦4,800 = ₦96,000, paid"
    assert (
        describe(Event(kind="sale", crates=15, unit_price=5000, customer="Mama Tunde", paid=False))
        == "15 crates sold to Mama Tunde at ₦5,000 = ₦75,000, on credit"
    )
    assert describe(Event(kind="payment", customer="Alhaji Musa", amount=40000)) == "Alhaji Musa paid ₦40,000"


def test_every_fixture_message_is_grounded_and_recordable_as_written():
    """The 30 synthetic messages are the offline stand-in's answers and the yardstick for
    reading accuracy on a live model, so their expected events must pass our own checks."""
    fixtures = load_fixtures()
    assert len(fixtures) == 30 and len({f["id"] for f in fixtures}) == 30
    assert len({f["text"] for f in fixtures}) == 30
    for fixture in fixtures:
        expected = ReportDraft(events=[Event(**e) for e in fixture["events"]])
        assert problems(expected) == [], fixture["id"]
        assert ungrounded(expected, fixture["text"]) == [], fixture["id"]


def test_a_reading_in_kinds_and_field_names_of_the_models_own_is_refused_not_guessed_at():
    """The first live reading, oss-20b on the Portal for m01: every number right, under
    "feeding", "selling", "crate" and "price_per_crate". Which field a number belongs to is
    what a ledger is about, so the reader does not guess; the turn is asked again."""
    replies = json.loads((Path(__file__).parent / "portal_readings.json").read_text())["replies"]
    reply = next(r for r in replies if r["id"] == "read-m01-734e753d")
    assert '"kind":"selling","crate":20,"price_per_crate":4800' in reply["text"]
    with pytest.raises(ValueError, match="feeding|selling|kind"):
        read_draft(reply["text"])


def test_the_reading_after_the_message_named_the_fields_differs_from_the_fixture_in_one_field():
    """The same model and message, read again once the message listed the kinds and fields:
    our names throughout. It also gave the feed the pen of the deaths, which the report does
    not state ("12 birds die for pen 3, we use 4 bag feed")."""
    replies = json.loads((Path(__file__).parent / "portal_readings.json").read_text())["replies"]
    reply = next(r for r in replies if r["id"] == "read-m01-7416735c")
    fixture = next(f for f in load_fixtures() if f["id"] == "m01")
    draft = read_draft(reply["text"])
    expected = ReportDraft(events=[Event(**event) for event in fixture["events"]])
    assert differences(draft, expected) == ["feed pen: first reading 3, second reading None"]
    assert problems(draft) == [] and ungrounded(draft, fixture["text"]) == []
