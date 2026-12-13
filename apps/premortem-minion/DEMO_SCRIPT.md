# PreMortemMinion — 2-Minute Walkthrough Script

**Target Duration:** ~1m 55s – 2m 10s (1080p, dark IDE theme)

---

### Scene 1 — Hook & Overview
- **Visual:** Intro title card lighting up the 4-step pipeline (`SaboteurMinion` -> `BreakerMinion` -> `SurgeonMinion` -> `ReVerifyBreakerSubagent`).
- **Narration:**
  > "Most of the time our tests only cover the happy path, and then something breaks in prod at 2 A.M. because of a null webhook, an empty cart, or a race condition."
  >
  > "So I built PreMortemMinion on the OpenMinion Python SDK. It's a small three-agent swarm that tries to break your service locally, patches what it finds, and proves the fixes actually hold."

---

### Scene 2 — The Target (`billing_api.py`)
- **Visual:** Scroll through `src/premortem_minion/demo_target/billing_api.py` highlighting Bugs 1–4.
- **Narration:**
  > "To test it out, I put together a local billing API called PulsePay with four pretty realistic bugs tucked inside."
  >
  > "There's an empty cart that divides by zero, a null webhook payload that crashes the handler, a negative refund that adds money instead of subtracting it, and an unlocked idempotency check that lets concurrent requests double-charge."

---

### Scene 3 — Live 4-Phase Swarm Run
- **Command:**
  ```bash
  .venv/bin/python -m premortem_minion demo --auto-approve-sandbox --output-dir ./demo_output
  ```
- **Visual:** Terminal execution and before/after Rich scorecard (`4 vulnerabilities exploited -> 0 remaining after patch`):
  - `POST /orders/quote`: `EXPLOITED [500]` -> `FIXED [400]`
  - `POST /webhooks/payment`: `EXPLOITED [500]` -> `FIXED [400]`
  - `POST /refunds`: `EXPLOITED [200]` -> `FIXED [400]`
  - `POST /charges`: `EXPLOITED [200, 200, 200]` -> `FIXED [409, 409, 200]`
- **Narration:**
  > "Let's run the swarm with one command. Everything goes through OpenMinion's real APIRuntime, PolicyCtl, MemoryBundle, and subagent contracts."
  >
  > "First up, SaboteurMinion runs strictly read-only. It reads through the source file in chunks and puts together four concrete attack scenarios."
  >
  > "Next, BreakerMinion hits our fail-closed approval gate, fires live requests and race bursts at an isolated copy of the app, and reproduces all four bugs."
  >
  > "Then SurgeonMinion pulls that crash evidence out of a portable MemoryBundle, writes a minimal fix checked with A-S-T parse, and hands off to a bounded re-verify subagent."
  >
  > "And there's the scorecard: four bugs exploited, zero left after the patch. Even that triple-charge 200-200-200 race turns into 409, 409, 200."

---

### Scene 4 — Generated Pre-Mortem Report
- **Visual:** Scroll through `demo_output/PREMORTEM_REPORT.md`.
- **Narration:**
  > "It also writes out a blameless PreMortem report with the exact HTTP requests that broke things, the patches applied, and runtime telemetry."
  >
  > "Ten tool calls, eight approvals granted with zero denials, three MemoryBundle ops, and two subagent handoffs."

---

### Scene 5 — OpenMinion 0.1.26 SDK Findings
- **Visual:** Scroll through `SDK_FINDINGS.md`.
- **Narration:**
  > "While pushing OpenMinion 0.1.26 this hard, I also ran into seven real SDK quirks worth flagging for the maintainers."
  >
  > "Things like missing default configs, Handoff dropping approval callbacks, shared-runtime subagent lockups, and tool output truncation around twelve hundred characters—all logged with exact file lines and workarounds."

---

### Scene 6 — Pytest Verification & Close
- **Command:**
  ```bash
  .venv/bin/pytest -v tests
  ```
- **Visual:** Pytest summary (`9 passed in 12.07s`), then clean outro card (`github.com/ayodejierioluwa/premortem-minion`).
- **Narration:**
  > "And on the testing side, the pytest suite checks path-traversal blocking, SSRF rules, fail-closed approvals, and the full end-to-end run: nine tests passing in twelve seconds."
  >
  > "So yeah, that's PreMortemMinion—break your own app before users do. The code's up on GitHub if you want to try it on your own services."
