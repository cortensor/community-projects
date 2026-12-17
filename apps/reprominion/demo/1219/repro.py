from openminion.modules.llm.providers.tool_calling import (
    detect_raw_tool_payload_json,
    extract_fallback_tool_calls_from_text,
)

ALLOWED = {"respond", "tool_request", "clarify"}


def inspect(text):
    calls = extract_fallback_tool_calls_from_text(
        text,
        model_name="gpt-oss-120b",
        allowed_tool_names=ALLOWED,
    )
    return [call.name for call in calls], bool(detect_raw_tool_payload_json(text))


wrapped = '{"tool_calls": [{"name": "respond", "arguments": {"answer": "Here is the plan."}}]}'
wrapped_names, wrapped_leak = inspect(wrapped)
assert wrapped_names == ["respond"], (
    f"wrapped respond payload should extract as respond; got calls={wrapped_names!r}"
)
assert wrapped_leak is True, (
    f"wrapped respond payload should remain detectable; leak_detected={wrapped_leak!r}"
)

negative = '{"answer": "requested JSON", "columns": ["step", "owner"]}'
negative_names, negative_leak = inspect(negative)
assert negative_names == [] and negative_leak is False, (
    "a requested JSON object with extra keys must not be treated as a tool payload; "
    f"got calls={negative_names!r}, leak_detected={negative_leak!r}"
)

neighbour = '{"freshness": {"mode": "local_only"}, "task_update": {"summary": "x"}}'
neighbour_names, neighbour_leak = inspect(neighbour)
assert neighbour_names == [] and neighbour_leak is False, (
    "a respond-shaped object missing required `answer` must not be treated as a tool payload; "
    f"got calls={neighbour_names!r}, leak_detected={neighbour_leak!r}"
)

bare = '{"answer": "Here is the plan.", "freshness": {"mode": "local_only"}}'
bare_names, bare_leak = inspect(bare)
assert set(bare_names) <= {"respond"}, (
    f"bare respond arguments must not be mapped to another tool; got calls={bare_names!r}"
)
assert bare_names == ["respond"] or bare_leak is True, (
    "bare respond arguments leaked: expected either calls=['respond'] or "
    "leak_detected=True, but got "
    f"calls={bare_names!r} and leak_detected={bare_leak!r}"
)
