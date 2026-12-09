# Error Handling

Source: https://www.openminion.com/docs/examples/patterns/error-handling/
Fetched: 2026-12-04

Error Handling
¶
Catch provider failures, caller-owned turn deadlines, and typed-output
validation failures separately. They have different causes and recovery paths.
import
logging
from
pydantic
import
BaseModel
from
openminion
import
(
Agent
,
AgentOutputValidationError
,
ProviderError
,
TurnTimeoutError
,
)
logger
=
logging
.
getLogger
(
__name__
)
class
Answer
(
BaseModel
):
answer
:
str
confidence
:
float
try
:
with
Agent
(
output_type
=
Answer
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
"Return the answer as JSON."
,
timeout_seconds
=
60
)
except
ProviderError
as
exc
:
logger
.
error
(
"provider failure"
,
extra
=
{
"code"
:
exc
.
code
,
"details"
:
exc
.
details
},
)
except
TurnTimeoutError
as
exc
:
logger
.
error
(
"turn deadline exceeded"
,
extra
=
{
"error"
:
str
(
exc
)})
except
AgentOutputValidationError
as
exc
:
logger
.
error
(
"invalid structured output"
,
extra
=
{
"raw"
:
exc
.
raw_text
})
else
:
consume
(
result
.
output
)
ProviderError
reports a recognized provider failure after retry exhaustion.
TurnTimeoutError
reports the caller-owned turn deadline; it is distinct from
a provider request timeout.
AgentOutputValidationError
preserves the model
text that failed validation. Do not convert any of these failures into a
plausible-looking result.
Run the complete example:
python
examples/sdk/error_handling.py
See
error_handling.py
and
Operations and Troubleshooting
.
