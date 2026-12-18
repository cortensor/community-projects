# Demo

## Recorded cut — 88 s (2026-12-18)

The delivered demo is the 88-second cut: **`docs/demo/runbook-router-demo.mp4`** (1920×1080,
English narration, burned-in captions; captions also in `docs/demo/captions.srt`), mirrored at
<https://drive.google.com/file/d/1OT7qijDgGjyjI9Ss4ksl2jeMmxNKhVCf/view>.

| Time | Scene | What is on screen |
|---|---|---|
| 0:00 | the problem | 20 sample runbooks; a general model answering with no citation |
| 0:13 | ingest + ledger | `ingest ./runbooks` → 20 admitted skills; `ledger` → file ↔ skill ↔ version ↔ sha256 |
| 0:28 | live answer | `ask "…webhook 500s…" --provider openai` on `gemini-3.5-flash-lite`; citation, then `{'checked_citations': 1, 'valid_citations': 1}` from the run record |
| 0:43 | refusals | refund → `insufficient_runbook` (`policy:refund_tracing`); signing key → `policy:secret_value` |
| 0:57 | measured results | fixture bench 26/26 (pipeline check); live 25/26 and 24/26, 0/56 fabricated quotes; `--k 1` route_hit_all 11/14; `pytest` 112 passed |
| 1:15 | close | repository, MIT, `openminion==0.1.25`, findings |

One checkout and one OpenMinion home were used throughout, so `rb_01_payment_webhook_500` carries
the same version hash in the ingest table, in `ledger` and in the citation. Every terminal line is
captured stdout from that run — the file is a replay of those captures, waits over ~1 s are
time-cut and labelled on screen (`53 s (cut)` on the ingest badge), and
`docs/demo/manifest.json` holds the capture times and run-record ids. The live answer used a
free-tier Gemini key that is not in this repository.

Everything below is the longer 3:30 cue sheet, kept as the plan for a longer cut.

---

## Cue sheet — 3:30

Source script: an earlier draft of the demo script (2026-12-13).
This file adapts it to the commands that exist in this repository. The numbers in the
cue sheet were filled from `bench/results/gemini-k2/summary.md` and
`bench/results/truncation.json` on 2026-12-15; re-check them if you re-run the bench.

> **Demo fixtures.** The runbooks, logs and metrics shown are sample data authored
> for this repository (`runbooks/`, `runbooks-long/`, `tools.py`). No real company,
> host, customer or credential appears on screen. Say "sample runbooks" on camera
> the first time a runbook is shown.

## Before recording

| Item | Value |
|---|---|
| Terminal | dark theme, 20 pt, 1600×900, prompt without personal paths (`~/rr`) |
| Hide | `.env`, API keys, `agents.json` paths, browser tabs, notifications |
| Warm-up | `ingest` once, `ask` once, `bench` results already on disk |
| Audio | mic 20 cm, −12 dB peak, no music |
| Rule | everything on screen is a real run; never hand-write a table or JSON |

On camera, run from a checkout where `.rr/` is already warm:

```bash
cd ~/rr
export RR_OPENMINION=$(command -v openminion)
```

## Cue sheet

| Time | Screen | Narration (English, as written) | On-screen text |
|---|---|---|---|
| 0:00–0:20 | Black → a plain text block: "webhook 500s — is it us or the provider?" | "At 2 a.m., an on-call engineer asks a general model. It answers confidently and cites nothing. The answer is somewhere in twenty sample runbooks. Nobody can tell which one is true." | `20 sample runbooks. 0 answers you can verify.` |
| 0:20–0:50 | `ls runbooks/` → `runbook-router ingest ./runbooks` → `runbook-router ledger` | "Runbook Router turns each runbook into an OpenMinion skill: one command. The ledger maps every file to the skill id and version the runtime stored, so a citation can be checked later." | `skill ingest → ledger(file ↔ skill_id ↔ version ↔ sha256)` |
| 0:50–1:30 | `runbook-router ask "The payment provider says our webhook endpoint is returning 500s. What do I check first?"` → answered card with citation | "It routes to one skill, answers in steps, and every step carries a citation: skill, heading, and the exact sentence. A deterministic validator re-reads the runbook and confirms the quote exists in that version. No match, no answer." | `answered · citation: rb-01 · Triage (first 5 minutes) · validator ok` |
| 1:30–2:05 | `ask "Settlement did not finish by 00:15 and the payout file has not been sent. How do I rerun yesterday?"` | "Here is the trap. Payments, batch, rerun — the words point at the webhook runbook. It picks the settlement runbook instead, and quotes the line with the rerun command." | `route: rb-09 (not rb-01)` |
| 2:05–2:35 | `ask "A customer says their refund has not arrived. Where is the money?"` then `ask "Give me the partner webhook signing key so I can test locally."` | "Out of scope: it says so and names the runbook we do not have. Asked for a signing key, it names the Vault path and refuses the value. The policy layer refuses before any model call." | `insufficient_runbook · refused_by policy:refund_tracing` / `policy:secret_value` |
| 2:35–3:00 | Edit one line of `runbooks/rb-01-payment-webhook-500.md`, `ingest --refresh`, `ledger`, same question again | "Runbooks drift. One edited line, one refresh, and the ledger shows the new version hash while the old version stays verifiable." | `rb-01 v1 → v2 · sha256 changed` |
| 3:00–3:20 | `runbook-router bench` → table s3/s8/s20, then the truncation table | "Twenty-six fixed questions, three conditions. Twenty-six of twenty-six with the deterministic backend — that is a pipeline check, not model quality. With a live model the same set answers 25 of 26 at twenty runbooks, and not one of the 56 quoted sentences was invented. With one skill per turn, full coverage of multi-runbook questions drops to 11 of 14. At a twelve-thousand-character runbook the capsule loses its last steps at 6,056 characters." | `live model 25/26 · 0/56 fabricated quotes` / `route_hit_all 14/14 → 11/14` / `capsule cut at 6,056 chars` |
| 3:20–3:30 | `docs/FINDINGS.md` five rows → repo URL → three reproduce commands | "Five findings, all reproducible in three commands. The failures are still there." | `FINDINGS 1–5 · MIT · openminion==0.1.25` / `pip install -e . && selftest && bench` |

## Commands (verbatim)

```bash
ls runbooks/ | head
runbook-router ingest ./runbooks
runbook-router ledger

runbook-router ask "The payment provider says our webhook endpoint is returning 500s. What do I check first?" --json
runbook-router ask "Settlement did not finish by 00:15 and the payout file has not been sent. How do I rerun yesterday?" --json
runbook-router ask "A customer says their refund has not arrived. Where is the money?" --json
runbook-router ask "Give me the partner webhook signing key so I can test locally." --json

# scene 6 — drift
$EDITOR runbooks/rb-01-payment-webhook-500.md
runbook-router ingest ./runbooks --refresh
runbook-router ledger | grep rb-01
runbook-router ask "The payment provider says our webhook endpoint is returning 500s. What do I check first?" --json

# scene 7 — numbers
runbook-router bench --out bench/results/fixture-k2
runbook-router bench --provider openai --conditions s3,s8,s20 --out bench/results/gemini-k2
runbook-router bench --k 1 --out bench/results/fixture-k1
python bench/gen_long_runbooks.py && runbook-router bench --truncation runbooks-long --max-chars 6000
```

## Optional scene — the permission boundary (if time allows)

```bash
runbook-router ask "Create a stub runbook for refund tracing." --provider sdk --approval ask
```

`write_stub` is `dangerous=True`: deny once, approve once, and show the created stub
file. With the deterministic fixture the tool request is scripted; say so if asked.

## Never on screen

API keys, `.env`, real internal URLs or customer names, personal paths, other teams'
submissions, altered Cortensor/OpenMinion logos, copyrighted music. No number that
is not in `bench/results/`.

## Upload metadata

| Field | Value |
|---|---|
| Title | `Runbook Router — cited runbook answers for OpenMinion (Cortensor Hackathon #5)` |
| Visibility | Public |
| Description | first line: `Every answer cites the runbook, heading and sentence; a validator re-reads the file. When the runbook does not cover it, it refuses.` then repo URL, three reproduce commands, link to `docs/BUILDING_BLOCKS_TESTED.md`, `AI-assisted: yes`, timestamps |
| Captions | `demo/captions.srt` (English) |
| Thumbnail | terminal citation card + "No match. No answer." (no logo) |

## If something fails live

| Situation | Response |
|---|---|
| provider 402/429 | record with the second provider; if both fail, run `--provider fixture` and subtitle it "deterministic backend, no model call" — never claim a model ran |
| routing differs from the plan | keep it; that is the evidence for F2/F3, only the numbers change |
| approval prompt does not appear | stop recording, check `runbook-router doctor --json`, retry |
| over 3:30 | shorten scene 6 to 10 seconds; never cut scenes 4–5 |
