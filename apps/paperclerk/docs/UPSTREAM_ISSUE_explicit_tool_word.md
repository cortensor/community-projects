# Draft issue for openminion/openminion

**Title:** brain: any prose containing the word "time" or "location" seeds an act turn (explicit_tool_sequence false positive)

## Summary

`recovery.py` rewrites a model's `respond` entry decision into an `act`
decision whenever `explicit_tool_name_sequence(user_input)` returns a time- or
location-family tool. That parser treats every lowercase word that normalises
to a registered tool name as an explicit request, so ordinary prose such as
"I had a great time." or "To change the time, reply to this message" forces
the act path, an extra act call and a closure-judge call.

## Version and environment

- openminion 0.1.25 (PyPI), Python 3.13, Windows 11
- Provider: Ollama, `qwen3:4b-instruct` (any provider is affected; the parser runs before the provider)

## Minimal reproduction (no model)

```python
from openminion.modules.brain.tools.parser.sequence import explicit_tool_name_sequence

print(explicit_tool_name_sequence("I had a great time."))              # ('time',)
print(explicit_tool_name_sequence("Return the overdue book on time."))  # ('time',)
print(explicit_tool_name_sequence("Our location is Seoul."))           # ('location',)
```

## End-to-end reproduction

```python
from openminion import Agent

letter = ("This is a reminder of your check-up appointment. "
          "To change the time, reply to this message.")
with Agent(instructions="Summarise the letter in one sentence.", tools=[]) as agent:
    result = agent.run(letter, timeout_seconds=600)
print(result.metadata.get("llm_call_counts_by_purpose"))
```

Telemetry for the same turn shape (`telemetry/telemetry.db`):

```text
brain.entry                         reason_code=entry_text_response
brain.decision.explicit_tool_seeded tool_sequence=["time"] source_reason_code=entry_text_response
brain.entry                         reason_code=explicit_tool_sequence
llm.call.completed                  purpose=act
llm.call.completed                  purpose=judge
```

Changing only "the time" to "the slot" in the same letter gives a two-call
`respond` turn (entry, freshness_classify).

## Expected

Only explicit requests seed a tool sequence: backticked names, the
`tool <name>` command form, or an imperative such as "use/run/call the time
tool". Prose that merely contains the word keeps the model's decision.

## Actual

Any occurrence of the bare word seeds the act path.

## Impact

Apps that pass human-written text through an Agent (mail, documents, notes,
tickets, transcripts) pay an extra act call plus a closure-judge call on most
inputs. On a local CPU model this turned a 40-second turn into 3-9 minutes, and
twice into a fail-closed turn when the judge reply hit the output cap.

## Possible fix

In `recovery.py`, seed from bare tokens only when the text names the tool as
a tool, for example:

```python
_EXPLICIT_REQUEST_RE = re.compile(
    r"(?:\b(?:use|run|call|invoke)\s+(?:the\s+)?(?P<a>[a-z][a-z0-9_.-]*)\s+tool\b)"
    r"|`(?P<b>[^`]+)`"
)
```

and fall back to the model's decision otherwise. A regression test can
assert `explicit_tool_name_sequence`-based seeding does not fire for
"I had a great time." while it still fires for "use the time tool".
