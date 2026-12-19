# AgentLimit status

- Status: active; Cortensor Hackathon #5 submission.
- Source: https://github.com/Gosho1992/agentlimit-hetzner
- DoraHacks BUIDL: https://dorahacks.io/build/55451 (Under Review)
- SDK: `openminion==0.1.25`.
- Workflow: four typed tools inspect, start bounded useful work, poll terminal state, and retrieve signed evidence.
- Verification: 146 unit tests passed with 1 skip; SDK integration test file 4 passed; frontend build passed; Docker suite 16 explicit skips where Docker was unavailable.
- Known limits: shared-kernel Docker, no fresh real-model evidence in the cited checkout, and Python 3.11 unavailable in that environment.
