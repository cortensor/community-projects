# Smokejack report: OpenMinion

Generated 2026-12-09T04:42:05Z. Mode: with-diagnosis.

## Environment

- openminion: 0.1.25
- smokejack: 0.1.0
- python: 3.12.3
- os: Linux 6.8.0-151-generic (x86_64)
- interpreter: python
- target_commit: 19ec40c
- provider: openrouter / xiaomi/mimo-v2.6-flash

## Summary

0 passed, 1 failed, 0 could not run.

| Step | Status | Exit | Time | Triage | Failed assertions |
| --- | --- | --- | --- | --- | --- |
| `delegation_handoff` | FAIL | 0 | 13.3s | policy confirmation: transfer_to_researcher (Risk: write) | telemetry tool.execution.completed where tool_name == 'transfer_to_researcher', status == 'succeeded' present |

## Diagnosis agent

- Tool exposure path: `native` (the SDK exposed the tools on its own)
- Approvals: 0 asked (0 through approval_callback, 0 as a text confirmation reply)

## delegation_handoff: FAIL

SDK example: peer handoff through transfer_to_researcher

Command: `python examples/sdk/delegation.py --mode handoff`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| telemetry llm.call.completed where purpose == 'entry', tool_schema_count >= 1 present | ok | 1 of 3 'llm.call.completed' events matched (purpose seen: ['reflect', 'entry', 'freshness_classify']; tool_schema_count seen: [None, 1]) |
| telemetry tool.execution.completed where tool_name == 'transfer_to_researcher', status == 'succeeded' present | FAILED | 0 of 0 'tool.execution.completed' events matched (tool_name seen: []; status seen: []) |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

Triage: **policy confirmation: transfer_to_researcher (Risk: write)**. transfer_to_researcher stopped at an action-policy confirmation (risk write, reason UNKNOWN_REVERSIBILITY); the tool was exposed to the model (exposed_tool_count=1)

<details><summary>Evidence</summary>

stdout (tail):
```
paused: the policy asks the operator before the handoff runs.
The text below is that operator prompt, not the researcher's answer:
openminion: Policy confirmation required.
transfer_to_researcher
Risk: write
Side effects: local
Reversibility: unknown
Reason: UNKNOWN_REVERSIBILITY
Choices: allow_once, allow_session, deny
Reply exactly yes or allow_once to allow once, session or allow_session to allow this tool for the session, or no or deny to cancel.
This script ends here. An application that keeps its Agent open
answers the same prompt on the waiting thread, for example
agent.run("yes", thread_id='aaac09709327430595943d3eb12e1895:470d6780d26248a5a241430a8c995b16').
```
Telemetry facts:
```
t=7.63 event=llm.call.completed purpose=reflect provider=openrouter model=xiaomi/mimo-v2.6-flash
t=10.63 event=llm.call.completed purpose=entry provider=openrouter model=xiaomi/mimo-v2.6-flash tool_schema_count=1 exposed_tool_count=1 entry_tool_spec_count=1 finish_reason=tool_calls
t=11.86 event=llm.call.completed purpose=freshness_classify provider=openrouter model=xiaomi/mimo-v2.6-flash
t=12.0 event=policy.applied outcome=REQUIRE_CONFIRMATION
t=12.06 event=agent.turn.completed status=completed duration_ms=7036.898017046042
```

</details>

### Diagnosis

The delegation_handoff step never executed transfer_to_researcher: zero tool.execution.completed events were emitted because policy.applied returned REQUIRE_CONFIRMATION and the turn ended after the confirmation gate instead of running the handoff tool.

- Suspected root cause: The confirmation policy applied to handoff tools in src/openminion/modules/tool/exposure/service.py (used by src/openminion/api/handoff.py) classifies transfer_to_researcher as requiring confirmation — risk appears to be guessed from the transfer_to_* tool-name substring — so the tool call is halted before execution, consistent with upstream issue #284.
- Confidence: high
- Known upstream: yes
- Upstream: https://github.com/openminion/openminion/issues/284
- Files: `src/openminion/modules/tool/exposure/service.py`, `src/openminion/api/handoff.py`, `examples/sdk/delegation.py`
- Suggested fix: Stop deriving risk/confirmation from substrings of the tool name in the exposure policy (service.py); classify transfer_to_researcher by its actual declared risk metadata so it executes without a blocking confirmation, and verify examples/sdk/delegation.py passes the handoff through without triggering REQUIRE_CONFIRMATION. Re-test until a tool.execution.completed event with tool_name=transfer_to_researcher and status=succeeded is present.

<details><summary>Investigation notes</summary>

raise ValueError(f"{field_name} is required")
55:         if self.memory_posture not in {"none", "read_only_bounded"}:
56:             raise ValueError(f"unsupported memory_posture: {self.memory_posture!r}")
57:         if self.memory_posture == "read_only_

-----

Source src/openminion/modules/tool/exposure/service.py (lines 1-90):
1: from __future__ import annotations
2: 
3: import logging
4: import math
5: import time
6: import uuid
7: from collections import deque
8: from collections.abc import Callable, Iterable, Mapping, Sequence
9: from threading import RLock
10: from typing import Any
11: 
12: from openminion.modules.tool.contracts import ProviderToolSpec
13: from openminion.modules.tool.constants import TOOL_EXPOSURE_EVENT_HISTORY_LIMIT
14: from openminion.modules.tool.errors import ToolRuntimeError
15: 
16: from .contracts import (
17:     ExposureReason,
18:     ToolCatalogCard,
19:     ToolExposureDecision,
20:     ToolExposureProfile,
21:     ToolExposureSession,
22: )
23: from .defaults import requires_explicit_exposure_profile
24: 
25: _LOG = logging.getLogger(__name__)
26: 
27: 
28: def _tokens(values: Iterable[object] | object | None) -> frozenset[str]:
29:     if values is None:
30:         return frozenset()
31:     raw_values = (
32:         values if isinstance(values, (list, tuple, set, frozenset)) else [values]
33:     )
34:     return frozenset(
35:         str(value or "").strip() for value in raw_values if str(value or "").strip()
36:     )
37: 
38: 
39: class ToolExposureService:
40:     """Own explicit, scoped exposure decisions without interpreting user prose."""
41: 
42:     def __init__(self, profiles: Iterable[ToolExposureProfile] = ()) -> None:
43:         self._profiles: dict[str, ToolExposureProfile] = {}
44:         self._activations: dict[tuple[str, str, str, str], ToolExposureSession] = {}
45:         self._events: deque[dict[str, Any]] = deque(
46:             maxlen=TOOL_EXPOSURE_EVENT_HISTORY_LIMIT
47:         )
48:         self._event_sink: Callable[[dict[str, Any]], None] | None = None
49:         self._lock = RLock()
50:         self.register_profiles(profiles)
51: 
52:     def register_profiles(
53:         self, profiles: Iterable[ToolExposureProfile]
54:     ) -> tuple[str, ...]:
55:         """Register profiles; return the ids that were newly added.
56: 
57:         Profiles identical to an already-registered one are accepted as a
58:         no-op and are not reported, so callers can release exactly what they
59:         added via :meth:`unre

-----

Upstream search 'tool_name transfer_to_researcher':
- issue #284 [closed] [0.1.7] Handoff tools (`transfer_to_*`) stop at a "Risk: financial" confirmation: risk is guessed from substrings of the tool name https://github.com/openminion/openminion/issues/284
- issue #328 [closed] [0.1.8] Closure judge replaces a correct, tool-grounded answer with a refusal ("I do not have access to ...") https://github.com/openminion/openminion/issues/328

</details>

Agent tool calls: none. LLM calls: 6, tokens: 38920, time: 36.8s.

Model calls: entry 10.7s at 11.5s; freshness_classify Nones at 13.4s; act Nones at 25.8s; judge Nones at 28.9s; entry 5.2s at 34.3s; freshness_classify Nones at 36.7s

## Upstream searches

- `tool_name transfer_to_researcher`
  - issue #284 [closed] [0.1.7] Handoff tools (`transfer_to_*`) stop at a "Risk: financial" confirmation: risk is guessed from substrings of the tool name https://github.com/openminion/openminion/issues/284
  - issue #328 [closed] [0.1.8] Closure judge replaces a correct, tool-grounded answer with a refusal ("I do not have access to ...") https://github.com/openminion/openminion/issues/328
