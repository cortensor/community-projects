# Demo video script — TriageMinion (target 3–4 minutes)

The demo must stay honest about latency: on the reference hardware
(2 vCPU, no GPU) one live classification takes minutes, not seconds.
The script therefore runs **one issue live**, shows the **captured
evidence log** for the full seeded set, and labels every speed-up on
screen. Nothing in the video is a test double: the deterministic smoke
classifier never appears.

## Before recording (not filmed, or filmed at 20× with a caption)

```bash
cd <project root>
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
tools/ollama/bin/ollama serve &                 # or your own Ollama install
tools/ollama/bin/ollama pull qwen2.5:3b-instruct
scripts/run.sh .venv/bin/python scripts/configure_openminion.py --model qwen2.5:3b-instruct
scripts/run.sh .venv/bin/python examples/live_evidence_run.py \
    --label qwen2.5-3b-instruct --approve ISSUE-001,ISSUE-003 --reject ISSUE-002
```

The evidence run pre-computes the full-set results shown in Beat 3 and
warms the model. Reset to a clean staging state for the live beat:

```bash
rm -f data/pending/*.json data/outbox/*.json data/quarantine/*.json \
      data/memory/triage_memory.json
```

## Beat sheet

| Time | On screen | Narration (gist) | Commands |
|---|---|---|---|
| 0:00–0:25 | Title + README workflow diagram | "Maintainers drown in issue reports. TriageMinion classifies, dedups, and drafts — but nothing is finalized without a human." | — |
| 0:25–0:55 | `data/inbox/` — five files | "Five synthetic reports: a duplicate pair, a feature request, a question — and one malformed file." Open ISSUE-001 and ISSUE-005 briefly. | `ls data/inbox && cat data/inbox/ISSUE-001.json` |
| 0:55–2:00 | **Live scan of the full inbox** (recording sped up during model calls, caption: "sped up ×20 — one classification takes ~2–6 min on this 2-core box; timings in the evidence log") | "Each issue gets one agent run in a fresh session. The model replies in text; we extract and validate the JSON locally — because the SDK's typed output doesn't deliver the schema on this provider. That's finding K2." | `scripts/run.sh .venv/bin/python examples/run_triage.py --classifier sdk` |
| 2:00–2:35 | `data/pending/` proposals + `data/quarantine/` | Show ISSUE-003's proposal: `duplicate_of: ISSUE-001`, caught by memory. Show the ISSUE-005 quarantine record: "Malformed input is quarantined, never crashes the run, never reaches the gate." | `cat data/pending/ISSUE-003.json` · `cat data/quarantine/*.error.json` |
| 2:35–3:05 | **Approval gate** | "The model only proposes. A maintainer decides." Approve 001 and 003, reject 002; show files move to `data/outbox/` and memory updates. ISSUE-004 stays pending. | `scripts/run.sh .venv/bin/python examples/run_triage.py approve ISSUE-001` (×2, then `reject ISSUE-002`) · `ls data/outbox` |
| 3:05–3:30 | **Re-scan** | "A scheduled re-scan stages only new work. Everything decided is skipped from memory — no model calls at all." Edit ISSUE-001's body text first (editor visible), re-scan, and point at `changed_finalized`: "Changed after a decision? Flagged for a human, never silently reopened." | `scripts/run.sh .venv/bin/python examples/scheduled_rescan.py --classifier sdk` |
| 3:30–3:50 | Evidence log + findings | "The full live run — raw model outputs, timings, validated decisions — is captured in the repo." Show `logs/evidence-qwen2.5-3b-instruct/evidence.json` sanity scores, then `findings/findings.md` (K2/K3). | `cat logs/evidence-qwen2.5-3b-instruct/evidence.json` |
| 3:50–4:00 | Close | "Reproduce it: `pip install -r requirements.txt`, configure, one command. TriageMinion — an agent that does the reading, and leaves the deciding to you." | — |

## Honesty checklist for the edit

- [ ] Speed-ups during model calls are captioned with the factor and
      the real durations (from the evidence log).
- [ ] The full-set numbers quoted on screen come from
      `logs/evidence-*/evidence.json`, not from the smoke classifier.
- [ ] The words "test double" never describe anything shown as a model
      result.
- [ ] Total runtime lands inside the 1–5 minute requirement.
