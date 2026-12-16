# ScreenReceipt

**Check the listing before you trust it.** ScreenReceipt is a scam-screening agent for marketplace listings, rental ads, and job offers, built on the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5.

- **Source repository:** https://github.com/GHEA12/screenreceipt
- **Demo video:** https://youtu.be/mXC3yngCe7E
- **Owner:** [@GHEA12](https://github.com/GHEA12)
- **Category:** `apps`
- **Status:** Active — see [STATUS.md](STATUS.md)
- **Release notes:** [RELEASE.md](RELEASE.md)
- **License:** MIT

## The design rule

**The model never collects the facts.** Deterministic tools collect the evidence first; the judge only reasons over those facts and must return a typed verdict. Every run then appends a hash-chained receipt that anyone can re-verify offline, so an agent's verdict can be audited later instead of trusted blindly.

## How it works

1. **Five deterministic fact checks** (`screenreceipt/facts.py`) scan the listing for:
   - red-flag phrases,
   - off-platform contact lures,
   - urgency / pressure language,
   - price anomalies against a reference price, and
   - missing or inconsistent details.
2. **OpenMinion tools** (`screenreceipt/agent.py`) register the same checks as run-scoped, read-only, idempotent decorated tools, with a durable session and — in live mode — a typed `ScreenVerdict` output (a pydantic model), so the verdict has a fixed, auditable shape.
3. **Two interchangeable judges** (`screenreceipt/judge.py`) produce the same `ScreenVerdict`: an offline rule-based judge for credential-free runs, and a model judge for live runs through whichever provider the OpenMinion config selects — including the Cortensor Router / Cortensor Portal (hosted, experimental; needs team access).
4. **Hash-chained receipts** (`screenreceipt/receipts.py`) append one receipt per run to `receipts.jsonl` — listing hash, facts hash, verdict, provider, model, mode (`live` / `mock`), previous receipt hash, and receipt hash. `python screen.py verify` recomputes the whole chain offline.

In live mode the model must return the typed verdict; if it does not, the run fails loudly. There is no silent fallback, and a receipt records `mode: "live"` only for a genuine model verdict.

## Demo highlights

The [demo video](https://youtu.be/mXC3yngCe7E) walks through the full flow:

- A too-good-to-be-true listing is screened live and returned as **HIGH_RISK**, with the evidence laid out check by check.
- A legitimate listing comes back **CLEAR** — the agent is not just a flag-everything alarm.
- The receipt chain is then re-verified offline, showing the verdicts can be audited after the fact.

## Run it

The code lives in the source repository:

```bash
git clone https://github.com/GHEA12/screenreceipt.git
cd screenreceipt
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Offline judge + a real OpenMinion echo smoke turn per screen:
.venv/bin/python screen.py screen examples/scam-listing.json
.venv/bin/python screen.py screen examples/legit-listing.json
.venv/bin/python screen.py verify
```

Expected: the scam listing returns `HIGH_RISK`, the legit one `CLEAR`, and `verify` reports the chain intact. Reports land in `runs/`, facts next to them, receipts in `receipts.jsonl`. Mock/offline mode needs no credentials; see the source README for going live with a real model, including Cortensor.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

21 tests cover the five fact checks, judge thresholds and fact/verdict consistency, and receipt chaining and verification.

## Notes

- ScreenReceipt is a screening aid, not a guarantee: it surfaces evidence and a risk verdict so a person can decide before paying, transferring, or moving off-platform.
- Building-block findings and rough edges from bring-up are documented in `BUILDING_BLOCKS.md` in the source repository.
- Built with AI assistance, disclosed per the hackathon's explainability condition.
