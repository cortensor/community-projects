# Agent(output_type=list[Model]) silently returns a list of characters

**Environment:** openminion 0.1.25 (PyPI), Python 3.12, Linux, provider `echo` (no network needed).

## Summary

`Agent._coerce_output` handles pydantic models, and for any other `output_type` calls
`self.output_type(text)` (`src/openminion/api/agent.py:280` at v0.1.25; unchanged on `dev` as of 2026-12-04). For a parametrised generic such as
`list[Item]` that is `list(text)`, so the run "succeeds" and returns a list of single characters.
No `AgentOutputValidationError` is raised, so callers cannot tell anything went wrong.

`API_COMPATIBILITY.md` documents structured output for Pydantic models only, so non-Pydantic
types may be out of scope; the problem reported here is that they return a wrong value silently
instead of raising.

## Reproduce

```python
from pydantic import BaseModel
from openminion import Agent

class Item(BaseModel):
    name: str

with Agent(output_type=list[Item]) as agent:     # after `openminion config init`
    out = agent.run('[{"name": "x"}]').output
print(type(out).__name__, out[:5])
```

**Observed:** `list ['o', 'p', 'e', 'n', 'm']` (the characters of `openminion: [{"name": "x"}]`; the
`openminion: ` prefix comes from the echo provider on the console channel, see #567; with a real
model the result would start `['[', '{', ...]`).

**Expected:** either a `list[Item]` (`[Item(name='x')]`), or an `AgentOutputValidationError`
saying the type is unsupported.

Control: `output_type=Item` with `{"name": "x"}` returns `Item(name='x')`.

## Fix idea

Validate non-`BaseModel` output types with `pydantic.TypeAdapter(output_type).validate_json(...)`
(using the same JSON recovery as the model path, which would also have to accept a top-level
array), and raise `AgentOutputValidationError` on failure instead of calling the type on the text.
At minimum, reject `typing.get_origin(output_type) is not None` with a clear error.

Script: `spikes/bug2_structured_output.py`, case B.
