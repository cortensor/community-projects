# Night Shift — Demo Script (about 3 minutes)

The video follows this script. Every step can be repeated from a clean clone (see the README), except the live channel and the VM, which are linked.

1. **0:00–0:15 — The result first.** The public Telegram channel ([`t.me/s/cortensor_night_shift`](https://t.me/s/cortensor_night_shift)) on a phone: this morning's report, posted by an agent that has run unattended on a small VM since 3 Dec. One sentence: "Every number in this message was checked against stored data before it was posted."
2. **0:15–0:50 — Why you can trust it.** `runs/sample-soak/verifier_correction_example.json`: a draft claiming "450 active nodes, 99.8% uptime" is given to the verifier subagent, which blocks it; the grounding check rejects the same numbers. Then the deterministic report that goes out instead, built from the same stored readings.
3. **0:50–1:30 — How it works.** `night-shift collect` (live explorer, dashboard and Portal readings into SQLite), then `night-shift report --no-telegram --no-model` (the grounded report from those readings). The workflow diagram from `docs/ARCHITECTURE.md`: collectors, agent turns, grounding, verifier, Telegram, approval gate.
4. **1:30–2:10 — When things break.** `night-shift fault-inject` runs the six drills (model outage, network drop, mid-turn restart with a pending approval, disk warning, malformed upstream JSON, expired approval) and shows each recovery. Then the real ones from the VM run: the 4 Dec explorer and dashboard slowdown recovered by a retry, and the field-report table of every process start.
5. **2:10–2:45 — What we learned about OpenMinion.** `docs/FIELD-REPORT.md`: Building Blocks Tested, the bugs found in our own code on the VM, and the two upstream issues with their fix pull requests (#968/#983, #969/#982).
6. **2:45–3:00 — For node operators.** `/watch <node address>` in the bot's private chat, and the public status page with the 7-day run figures.

Commands:

```bash
night-shift collect
night-shift report --no-telegram --no-model
night-shift fault-inject
night-shift replay runs/sample-soak
```
