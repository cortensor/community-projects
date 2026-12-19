"""How a reply is read: every JSON value in it, and OpenMinion's own answer envelope opened.

OpenMinion asks the model to answer by calling its `respond` tool with the arguments
{"answer", "freshness"}. A model that writes those arguments as its visible reply (oss-20b
on Cortensor's Portal did, in most turns) gets them handed back as the reply text. These
are the rules that find the answer inside.
"""

from __future__ import annotations

import pytest
from openminion import AgentOutputValidationError, ProviderError

from outlast.agent_turn import answer_of, extract_json, json_candidates, json_values, refused_reply
from outlast.errors import OutputInvalid

ENVELOPE = '{"answer": "{\\"word\\": \\"hi\\"}", "freshness": "none"}'


def test_every_json_value_in_a_reply_is_found_in_order_and_none_twice():
    text = 'First {"a": {"b": [1]}} then [2, 3] and {"c": 4}.'
    assert list(json_values(text)) == [{"a": {"b": [1]}}, [2, 3], {"c": 4}]
    assert list(json_values("no braces here")) == []


def test_a_value_inside_a_broken_one_is_still_found():
    assert list(json_values('{"plan": {"title": "A"}, "freshness": ...}')) == [{"title": "A"}]


def test_an_escape_written_between_the_parts_of_an_object_does_not_hide_it():
    """oss-20b wrote a backslash and an n after the opening brace. Between the parts of an
    object that is noise; inside a string it is still a line break."""
    reply = '{\\n"title": "A",\\n "notes": "one\\ntwo"}'
    assert "\n" not in reply
    assert list(json_values(reply)) == [{"title": "A", "notes": "one\ntwo"}]


def test_the_answer_envelope_is_opened():
    assert list(json_candidates('{"answer": {"word": "hi"}, "freshness": "none"}')) == [{"word": "hi"}]
    assert list(json_candidates(ENVELOPE)) == [{"word": "hi"}]
    assert list(json_candidates('openminion: {"answer": "Here: [1, 2]"}')) == [[1, 2]]
    assert list(json_candidates('First {"x": 1}, then ' + ENVELOPE)) == [{"x": 1}, {"word": "hi"}]


def test_an_object_that_only_looks_like_the_envelope_is_given_as_it_is():
    plain = {"answer": "forty-two", "freshness": "none"}
    assert list(json_candidates('{"answer": "forty-two", "freshness": "none"}')) == [plain]
    assert list(json_candidates('{"answer": "{}", "unit": "kg"}')) == [{"answer": "{}", "unit": "kg"}]


def test_extract_json_gives_what_is_inside_the_envelope():
    assert extract_json(ENVELOPE) == {"word": "hi"}
    assert extract_json('{"word": "hi"}') == {"word": "hi"}
    with pytest.raises(ValueError):
        extract_json("no braces here")


def test_answer_of_takes_the_answer_out_of_the_envelope():
    assert answer_of('{"answer": "Layers need light.", "freshness": "none"}') == "Layers need light."
    with_speaker = 'openminion: {"answer": "Layers need light.", "freshness": {"domain": "general"}}'
    assert answer_of(with_speaker) == "Layers need light."
    assert answer_of(' {"answer": {"word": "hi"}}\n') == '{"word": "hi"}'


@pytest.mark.parametrize("text", [
    "Layers need light.",
    "openminion: Layers need light.",
    '{"word": "hi"}',
    'I thought about it and here it is: {"answer": "x", "freshness": "none"}',
    '{"answer": "x", "unit": "kg"}',
    '{"answer": ',
    '{"answer": 4, "freshness": "none"}',
])
def test_answer_of_leaves_any_other_reply_alone(text):
    assert answer_of(text) == text


def test_the_reply_an_agent_refused_for_its_shape_can_be_had_from_the_error():
    assert refused_reply(AgentOutputValidationError("not the shape", raw_text="openminion: hello")) == "openminion: hello"
    assert refused_reply(ProviderError("502")) is None
    assert refused_reply(OutputInvalid("too short")) is None

    class Lookalike(Exception):
        raw_text = "not from an agent"

    assert refused_reply(Lookalike()) is None
