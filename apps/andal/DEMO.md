# Demo script (about 4 minutes)

Record the terminal at a large font. Each step shows one claim, followed by the evidence for it.

**0:00 Problem (20 s).** Show `WHAT_WE_LEARNED.md` finding 1 and the Portal status page: one OpenMinion turn makes 7–10 LLM calls, and the Portal success rate is 45.9%. Say: "Small open models break the exact shapes OpenMinion needs. Andal is the reliability layer in between."

**0:20 Gateway live (60 s).**
```bash
andal gateway &                     # window 1
andal setup
andal bench --models portal/oss-20b --tasks tool_single --runs 1
```
In a second window, tail the ledger: `tail -f runs/ledger.jsonl`. Point at `retry:upstream_tool_contract`, `forced_tool_emulated` and `forced_tool_call_from_content`. Say: "The Portal rejected the tool call. Andal re-asked for plain JSON, rebuilt the call and conformed it to the schema."

**1:20 Evidence, offline (50 s).**
```bash
pytest -q
andal report evidence/portal
andal doctor --ledger evidence/portal/ledger.jsonl
```
Show the raw vs andal table and the doctor's suggested profile.

**2:10 Trust gate (60 s).**
```bash
python examples/trusted_refund.py
```
Show the votes, the decision and `verify_receipts` returning `(True, n, "")`. Then edit one receipt line by hand, rerun `python -c "from andal.trust import verify_receipts; print(verify_receipts('runs/receipts.jsonl'))"` and show the tampering being caught.

**3:10 Lint (30 s).**
```bash
andal lint path/to/an/openminion/project
```
Show one finding with its upstream issue link.

**3:40 Close (20 s).** Show the README table of the four parts. Say: "No fork of OpenMinion is needed: point agents.json at the gateway. MIT licensed. Findings filed in WHAT_WE_LEARNED."
