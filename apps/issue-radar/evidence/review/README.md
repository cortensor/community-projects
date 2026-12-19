# The measurements behind the re-scoped findings

`measure_variants.py` re-runs, in one command, the four measurements that changed how
this project reports P02, P03, P07 and P08 on 2026-12-03. It needs no network and no
model; every provider call is served by `probes/mock_provider.py`.

```bash
PYTHONPATH=src:probes .venv/bin/python evidence/review/measure_variants.py
```

Expected output shape (0.1.22; on 0.1.25 the P02/P03 lines print `OK` instead):

```
P02 turn without default_channel -> RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)
P03 first  -> RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)
P03 second -> ValueError: Session 'poisoned' belongs to channel '', not 'console'

  task_update=none             tool ran: True
  task_update=start-only       tool ran: False
  task_update=valid            tool ran: True
  task_update=mismatched-quote tool ran: False
  tool declares task_update -> default: The selected tool uses the reserved entry argument task_update…

  forced=True  tools per request: [['alpha_tool'], …, ['alpha_tool', 'beta_tool'], …]
  forced=False tools per request: [['alpha_tool', 'beta_tool'], …, ['alpha_tool', 'beta_tool'], …]
```

What each line settles:

| Measurement | What it settles |
|---|---|
| P02 / P03 | the channel gate refused turns on ≤0.1.24 and no longer does on 0.1.25 |
| `valid` task_update | the tool still runs — the runtime repairs the payload, so P07 is not a lost call |
| `start-only` / `mismatched-quote` | the call is discarded — this is P10 (upstream #719) |
| declares `task_update` | the whole turn is refused before any model call |
| forced=True | the forced tool is the only one on the entry request; the full set returns after the tool result |

The scripts that produced the first version of these numbers (one per question, with
local paths) are not needed: this file is the consolidated, committed version.
