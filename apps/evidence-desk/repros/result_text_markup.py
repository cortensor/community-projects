#!/usr/bin/env python3
"""result.text carries runtime markup ("<agent-name>: " prefix).

Echo provider, no API key needed. A programmatic SDK result that
applications may display or store verbatim should be clean text.
"""
from _common import echo_config, print_ids
from openminion import Agent

with Agent(
    instructions="Answer briefly.",
    session_id="repro-result-text",
    config_path=echo_config(),
) as agent:
    result = agent.run("Say hello", timeout_seconds=60)

print("result.text:", repr(result.text))
print_ids(result)
print("EXPECTED: result.text is the reply text only, e.g. 'Say hello' "
      "(echo) with no agent-name prefix")
print("OBSERVED on 0.1.25: result.text is prefixed with '<agent-name>: ' "
      "(here 'default: '); a real-model packet-write reply also included "
      "<confident_complete/> and a <session_work_summary> block")
