"""#483 segments_to_messages emits 'memory' and 'self_awareness' system segments after the user turn_input.

Accepted fix: PR #505 (renderer order, 0.1.17) plus PR #816 (merged 2026-11-20): the maintainer's
0.1.20 acceptance pass found that the LLM request schema (PromptBlockKind on TextContentPart)
rejected the memory/self_awareness block kinds, so Agent.run failed before any provider request
whenever those blocks were present. The awaiting-release label tracks #816.
Tested: (1) segments_to_messages renders memory and self_awareness before the user turn_input,
and (2) each rendered message's block_kind is accepted by llm.schemas.TextContentPart. BUG if
either fails.
Source: written from the issue text and the maintainer's 0.1.20 comment.
"""
import os
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from pydantic import ValidationError

from openminion.modules.context.schemas import ContextSegment
from openminion.modules.context.segment.messages import segments_to_messages
from openminion.modules.llm.schemas import TextContentPart

segments = [
    ContextSegment(id="sp", bucket="static_prefix", role="system", content="static", token_estimate=1),
    ContextSegment(id="sa", bucket="self_awareness", role="system", content="self", token_estimate=1),
    ContextSegment(id="mem", bucket="memory", role="system", content="mem", token_estimate=1),
    ContextSegment(id="ti", bucket="turn_input", role="user", content="hello", token_estimate=1),
]
order = [m.meta.get("block_kind") for m in segments_to_messages(segments)]
if "turn_input" not in order or not {"memory", "self_awareness"} <= set(order):
    print(f"unexpected order: {order}; cannot decide")
    sys.exit(3)
ti = order.index("turn_input")
if order.index("memory") > ti or order.index("self_awareness") > ti:
    print(f"BUG: renderer order={order}")
    sys.exit(1)

rejected = []
for kind in order:
    try:
        TextContentPart(text="x", block_kind=kind)
    except ValidationError:
        rejected.append(kind)
if rejected:
    print(f"BUG: order ok but the LLM request schema rejects block kinds {rejected}")
    sys.exit(1)
print(f"FIXED: order={order}; request schema accepts every rendered block kind")
sys.exit(0)
