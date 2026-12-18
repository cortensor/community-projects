# Submission — Cortensor Hackathon #5

- Project: ShiftHandover Agent (v0.1.0, MIT)
- Source repository: https://github.com/aseijuro730-lgtm/shift-handover-agent
- SDK: OpenMinion 0.1.25 (Python), pinned in requirements.txt
- Demo model: qwen2.5:1.5b via local Ollama (tools-capable, $0, reproducible
  offline). Any tool-capable provider configured via `openminion setup`
  also works; Cortensor Portal is a drop-in when access is available.
- Demo video: docs/demo/shift-handover-demo.mp4 (real run output)
- SDK workflow: docs/SDK_WORKFLOW.md
- Building blocks tested: docs/BUILDING_BLOCKS_TESTED.md
- What we learned: docs/WHAT_WE_LEARNED.md

## Run it
```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
ollama pull qwen2.5:1.5b   # or configure any tool-capable provider
.venv/bin/openminion config init --provider ollama --force
# set providers.ollama.model = "qwen2.5:1.5b" in .openminion/agents.json
.venv/bin/python agent.py examples/sample_shift_log.csv --yes
```
