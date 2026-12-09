# Structured Output

Source: https://www.openminion.com/docs/examples/python/structured-output/
Fetched: 2026-12-04

Structured Output
¶
Pass a Pydantic model as
output_type
when downstream code needs a validated value instead of free text.
from
pydantic
import
BaseModel
from
openminion
import
Agent
,
AgentOutputValidationError
class
Review
(
BaseModel
):
decision
:
str
reason
:
str
try
:
with
Agent
(
instructions
=
"Return JSON with decision and reason string fields."
,
output_type
=
Review
,
)
as
agent
:
result
=
agent
.
run
(
"Approve a demo with passing tests."
)
print
(
result
.
output
.
decision
)
except
AgentOutputValidationError
as
exc
:
print
(
exc
.
raw_text
)
result.output
contains the validated model.
result.text
retains the selected raw reply text. Validation failures preserve model output in
raw_text
; they do not invent missing fields.
Run
structured_output.py
:
python
examples/sdk/structured_output.py
Provider considerations
¶
Structured output reliability is model- and provider-dependent. Keep instructions explicit, use a small schema, and show validation failures in demos. A provider returning valid text is not proof that it reliably follows the requested schema.
