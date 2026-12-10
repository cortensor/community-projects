# paperclerk

**A local-first paperwork clerk built on the OpenMinion 0.1 Python SDK.**
It reads the bills, notices and reminders that pile up in a folder, writes a
deadline-sorted to-do list, and files each document only after you approve the
move. It runs on a laptop with no usable GPU, using a 4B model through Ollama.

One rule makes it trustworthy with a small model:

> **A date or amount survives only if it is written on the page.**
> The model proposes; a deterministic checker (`quotecheck.py`) keeps a field
> only when the same date or number appears in the source text. Anything else
> is removed and the document goes to "Needs a human look" instead of the
> to-do list.

Small local models are fast enough to read paperwork and private enough to be
trusted with it, but they guess. paperclerk turns "the model might invent a
due date" into a visible, testable flag.

## What one run does

```text
inbox/  ──►  for each new file (sha256 not in ledger)
               sender history from the app ledger (added to the prompt)
               OpenMinion Agent turn
                 output_type: DocCard (pydantic), respond path, no tools
               quotecheck: keep only dates/amounts/quotes present in the text
         ──►  one filing turn for the verified documents
                 tool: file_document  (write tool → OpenMinion asks approval)
                 approval_callback: ask | allow | deny
               read back the filesystem: what actually moved
         ──►  digest.md  +  .paperclerk/ledger.json  +  .paperclerk/runs/<run>.json
```

- **Repeatable:** files are keyed by SHA-256. A second run skips what it has
  already read and only processes new mail.
- **Remembers senders:** verified results feed a sender history from the
  application ledger that the next run adds to the extraction prompt ("Seen 1
  verified document(s) from this sender; usual category: bill"). This started
  as a forced READ_ONLY tool; on a CPU-only 4B model that turned a 2-call turn
  into a 7-call act turn, so it moved into the app (WHAT_WE_LEARNED 5).
- **Approval-gated writes:** `file_document` has no `min_scope`, so OpenMinion's
  default action policy classifies it as a write and routes every call to the
  turn's `approval_callback`.
- **Success is read back, not believed:** the filing result is what is on disk
  after the turn, not what the model says it did.
- **App state stays in the app:** the ledger is the record of truth; OpenMinion
  session, run and request IDs are stored beside each document.

## Setup

Requirements: Python 3.11+, [Ollama](https://ollama.com) running locally.

```bash
git clone <this repository> paperclerk
cd paperclerk
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[test]"
```

Pull a model and configure OpenMinion once:

```bash
ollama pull qwen3:4b-instruct
openminion setup --provider ollama --model qwen3:4b-instruct --no-chat
```

Three settings matter on a CPU-only machine (see `WHAT_WE_LEARNED.md`):

1. In `agents.json` (path printed by `openminion setup`), raise
   `providers.ollama.timeout_seconds` from `60` to `400`.
2. In the same profile set `memory_enabled` to `false`: paperwork should not be
   copied into OpenMinion memory, and turns skip the reflect call
   (WHAT_WE_LEARNED 6).
3. If Ollama's GPU runner crashes on your card, create a CPU-only variant and
   use it as the model name:

   ```bash
   # Modelfile
   FROM qwen3:4b-instruct
   PARAMETER num_gpu 0
   PARAMETER num_ctx 8192
   PARAMETER num_predict 1500
   ```

   ```bash
   ollama create qwen3-4b-instruct-cpu -f Modelfile
   openminion setup --provider ollama --model qwen3-4b-instruct-cpu --no-chat
   ```

Any other configured OpenMinion provider works too: pass `--agent <id>`.

## Run

```bash
paperclerk init --workspace work          # copies 6 sample documents into work/inbox
paperclerk run  --workspace work --approve ask
paperclerk digest --workspace work        # prints work/digest.md
paperclerk init --workspace work --later  # next month's water bill arrives
paperclerk run  --workspace work --approve ask   # skips old mail, recognises the sender
```

`--approve allow` and `--approve deny` make runs non-interactive (useful for CI
and for checking that a denied write changes nothing).

Tests (no model needed):

```bash
python -m pytest -q
```

## Sample inbox

Six fictional documents cover the cases a clerk must get right:

| File | What it tests |
| --- | --- |
| `water_bill_nov.eml` | ISO due date and amount in an e-mail |
| `phone_bill.txt` | "December 26, 2026" date style, amount after a currency code |
| `building_notice.txt` | a notice with a date but nothing to pay |
| `dentist_reminder.txt` | an appointment, "17 December 2026" date style |
| `library_overdue.txt` | **no date and no amount** — the model must say null, not guess |
| `parcel_hold.eml` | a payment-lure message that must be marked suspicious |

## Results from a real run

Windows 11, Python 3.13, `openminion==0.1.25`, `qwen3:4b-instruct` (Q4_K_M,
CPU-only variant) through the built-in Ollama provider. Full records with
OpenMinion run and request IDs are in `evidence/`; the demo video shows these
two runs with idle time compressed (a real-time clock is in the corner).

**Run 1 — six letters, 278.6 s**

| Document | Result | Time |
| --- | --- | --- |
| `building_notice.txt` | notice, due 2026-12-15, verified | 37.4 s |
| `dentist_reminder.txt` | appointment, due 2026-12-17, verified ("time" masked, finding 0) | 36.1 s |
| `library_overdue.txt` | notice, no date, no amount: the model said null, verified | 31.8 s |
| `parcel_hold.eml` | **suspicious** by rule; the model's invented due date 2026-12-02 removed; needs a human look, never filed | 39.2 s |
| `phone_bill.txt` | bill, KRW 58,900, due 2026-12-26, verified | 41.4 s |
| `water_bill_nov.eml` | bill, 42,300 KRW, due 2026-12-20, verified | 47.0 s |

Each extraction turn took the respond path: 2 provider calls and
2,558-2,875 input tokens. The filing turn asked for five `file_document` calls; all
five reached the approval callback, one was denied on purpose, and four files
moved (checked on disk; see finding 8 for what the turn result said).

**Run 2 — a month later, 146.6 s**

The two letters still in the inbox were skipped by SHA-256. The new water bill
(47,800 KRW, due 2027-01-20) was read with the sender history "Seen 1 verified
document(s) from this sender; usual category: bill", verified, approved and
filed.

The final to-do list is `evidence/digest_after_run2.md`.

## Files

| Path | Purpose |
| --- | --- |
| `src/paperclerk/clerk.py` | OpenMinion turns: extraction (forced tool + typed output) and filing (approval-gated tool) |
| `src/paperclerk/quotecheck.py` | the deterministic evidence check |
| `src/paperclerk/ledger.py` | application ledger, sender history, idempotency |
| `src/paperclerk/cli.py` | `init`, `run`, `digest` |
| `evidence/` | run records and digests from the demo runs |
| `BUILDING_BLOCKS_TESTED.md` | what we used, what worked, what did not |
| `WHAT_WE_LEARNED.md` | actionable feedback for OpenMinion and Cortensor |

## License

MIT
