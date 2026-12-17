# SDK Workflow for `issue-triage-board`

This document describes the exact runtime call graph executed by the CLI
`triage_board.py`. All steps share a single OpenMinion **session_id** to keep
memory continuity.

```
┌─────────────────────┐
│  Load .openminion/   │
│  agents.json (config)│
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Pre‑analysis step  │
│  - compute age      │
│  - stale >90 d      │
│  - duplicate titles│
│    (difflib ≥ 0.72) │
└───────┬─────────────┘
        │
        ▼
┌─────────────────────┐
│  For each issue (N) │
│  ────────────────── │
│  Agent.run(          │
│    output_type=     │
│    IssueTriaged)    │
│    timeout=240s)    │
│  ↳ Returns pydantic │
│    IssueTriaged model│
│  ↳ Validation step  │
│    - if raw JSON    │
│      (task_update)  │
│      retry once     │
└───────┬─────────────┘
        │
        ▼
┌─────────────────────┐
│  Memory diff calc   │
│  (new/changed/      │
│   unchanged vs prior)│
└───────┬─────────────┘
        │
        ▼
┌─────────────────────┐
│  Render report      │
│  deterministic Jinja│
│  → report.md        │
└───────┬─────────────┘
        │
        ▼
┌─────────────────────┐
│  Forced tool turn   │
│  save_report(report)│
│  (dangerous=True)   │
│  ↳ approval_callback│
│     ├─ True  → write file   │
│     └─ False → print to stdout│
└─────────────────────┘
```

## Provider switching table

| Provider | Model                | `--provider` flag | Notes |
|----------|----------------------|-------------------|-------|
| Groq     | `openai/gpt-oss-120b`| `groq`            | Free tier, requires `GROQ_API_KEY`. |
| Gemini   | `flash-lite`         | `gemini`          | Works but closure‑judge often returns “unverified”. |
| OpenRouter| `nemotron`           | `openrouter`      | Similar latency to Groq. |
| Cortensor Portal | –            | `cortensor`       | Not tested (no access). |

All providers share the same OpenMinion SDK version `0.1.26`.
