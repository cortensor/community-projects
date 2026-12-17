#!/usr/bin/env python3
"""Minimal repro #3: Agent(output_type=Model) does not inject JSON Schema automatically.

In OpenMinion 0.1.27, Agent._build_payload() passes message/system prompt/tools,
but never injects output_type.model_json_schema() into instructions or
response_format. _coerce_output() validates client-side after the reply arrives,
so live models often invent mismatched JSON keys unless the caller embeds the
schema explicitly in instructions.
"""

from __future__ import annotations

import json
from pydantic import BaseModel

from openminion import Agent


class TargetShape(BaseModel):
    target_url: str
    readiness_score: int


def main() -> None:
    agent = Agent(name="demo", instructions="Return JSON.", output_type=TargetShape)
    payload = agent._build_payload("Evaluate https://router.local")
    print("Payload keys sent by OpenMinion:", sorted(payload.keys()))
    print("Contains response_format?:", "response_format" in payload)
    print("Schema embedded in override_system_prompt?:", "readiness_score" in payload.get("override_system_prompt", ""))
    print("Workaround: embed TargetShape.model_json_schema() explicitly in instructions ->", len(json.dumps(TargetShape.model_json_schema())), "bytes")


if __name__ == "__main__":
    main()
