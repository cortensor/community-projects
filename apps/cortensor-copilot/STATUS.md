# Status — cortensor-copilot

- **State:** Active (Cortensor Hackathon #5 Submission — OpenMinion `0.1.25` Python SDK)
- **Source Repository:** https://github.com/chrisdelon666/cortensor-copilot
- **Demo Video (1080p, 2:44):** https://youtu.be/4zt9YGXzgrU
- **Upstream OpenMinion PRs:**
  - https://github.com/openminion/openminion/pull/1069 (Cortensor URL resolution fix, targeted to `dev`, `28` unit tests PASS)
  - https://github.com/openminion/openminion/pull/1070 (Handoff whitespace guard fix, targeted to `dev`, `40` unit tests PASS)
- **Verification:** `13/13` local + bug-repro tests PASS; 3-stage live cloud model run (`minimax-m3`, `20` HTTP 200 hops, `163.07s`) saved in `live-9router-run-evidence.json`.
- **Transparent Scope Note:** Live Cortensor Portal inference was not executed because `CORTENSOR_API_KEY` requires Discord coordination; `probe_cortensor_endpoint` verified endpoint reachability and `HTTP 401` auth posture only.
