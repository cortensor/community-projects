# What We Learned

**The failing input matters.** Splitting on commas looks correct on plain CSV rows. The quoted input and two passing controls narrow the failure to handling quotes. A useful issue report should show a minimal failing input alongside a control.

**Cross-file failures need both sides.** The HTTP status by itself leaves many possible causes. The client parameter and the service check together explain the rejection. We require the two citations to support the same hypothesis.

## Suggestions for OpenMinion and Cortensor

| Observation | Suggested change | How to verify it |
| --- | --- | --- |
| A plan can fail parsing before a tool runs. | Ship offline encoding and parsing fixtures for valid tool calls, incomplete JSON, and extra fields. | A developer can reproduce each parser outcome and identify the failing field without an API key. |
| A provider confirmation and a test execution count different events. | Carry one redacted request ID from SDK encoding through transport and tool execution. | A developer can trace a report citation to one approved action without logging raw model output. |
| A cold Docker launch can fail before dispatch. | Track readiness, connection, inference, and cleanup separately. | An operator can distinguish a local startup delay from a model timeout and confirm whether quota was consumed. |
| Different providers can propose different tool sequences. | Include a Portal example that keeps the issue and tool policy fixed while changing providers. | Compare cited evidence, unresolved questions, tool calls, and token use across runs. |

The separate Portal path remains a future live comparison. The recorded demonstrations used DeepSeek.
