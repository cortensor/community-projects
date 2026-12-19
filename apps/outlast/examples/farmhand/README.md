# Farmhand

Staff of a poultry farm report in English or Nigerian Pidgin: "3 fowl die for pen 2. feed finish 5 bag". Farmhand turns each report into ledger rows the owner can trust. It is the example application for [Outlast](../../README.md).

```bash
make demo                                                  # the whole thing offline, about 30 s
uv run python -m examples.farmhand accuracy --provider stub-portal   # checks the accuracy harness; says nothing about a real model
uv run python -m examples.farmhand office --dir runs/office --provider portal   # the office service, live; needs keys
```

## How a report is handled

One report is one Outlast job with seven steps ([office.py](office.py)):

| Step | Kind | What it does |
| --- | --- | --- |
| `read` | model | An OpenMinion agent turns the message into typed events (`ReportDraft`) |
| `check` | code | Refuses a message with no farm event; lists every number and customer that is not in the message |
| `second_read` | model | An independent second reading by another agent; skipped after 8 failed tries |
| `compare` | code | The two readings, field by field |
| `anomaly` | code | Farm rules: many deaths in a pen, a price outside the usual range, an unknown customer |
| `approve` | wait | Anything listed above goes to the owner. The job waits, across restarts, for as long as that takes |
| `commit` | effect | The rows are written exactly once, marked `agree`, `single_read` or `owner_approved` |

A number reaches the ledger without the owner only when code found it in the message and, where there are two readings, both agree on what it means. No model step can write to the ledger.

A report that leaves out a detail the ledger needs, such as the price of a sale, cannot be read into one however often the model is asked. After three readings the job is refused with what is missing ("the reading is incomplete after three tries: sale needs unit_price"), so the staff member can send it again with the detail.

The readers have no tools. On OpenMinion 0.1.27 a turn that calls one tool makes eight model requests, and behind the Cortensor Portal preset no request is retried, so a tool-using turn would rarely finish. What a reader would have looked up (pens, usual prices, known customers) is checked by code after the reading.

## Files

| File | What is in it |
| --- | --- |
| [reading.py](reading.py) | The event types, reading a model's reply, and the checks that need no model |
| [fixtures.json](fixtures.json) | 30 synthetic reports (14 English, 16 Pidgin) with the events each should give |
| [ledger.py](ledger.py) | The ledger tables, the farm rules and the day's summary |
| [office.py](office.py) | The workflow above |
| [standin.py](standin.py) | The offline stand-in reader: answers from the fixtures, fails on purpose |
| [demo.py](demo.py) | Two services, a failing model, a SIGKILL, and a verdict computed from the ledger and the office's job store |
| [accuracy.py](accuracy.py) | One reading of each fixture by a provider's model, compared with what it should give; a turn that fails is tried again, up to four times |

## What the demo does not show

The model in the demo is the stand-in, so the demo says nothing about how well a real model reads these messages. The chat app and the owner are scripts. The waits between tries are shortened. How a real model read the 30 fixture messages is on [the live page](../../docs/results/live-portal.md), as far as that run got; the commands are in [the runbook](../../docs/runbooks/live.md).
