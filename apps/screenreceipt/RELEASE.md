# Release Notes

## [v0.1.0] - 2026-12-16

Initial community-projects listing for ScreenReceipt. Source: https://github.com/GHEA12/screenreceipt — demo: https://youtu.be/mXC3yngCe7E

### Added

- Scam-screening agent for marketplace listings, rental ads, and job offers, built on the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5.
- Five deterministic fact checks — red-flag phrases, off-platform contact lures, urgency language, price anomalies, and missing/inconsistent details — so the model never collects the facts.
- OpenMinion integration: checks as run-scoped, read-only, idempotent decorated tools, durable session, and typed `ScreenVerdict` output in live mode.
- Two interchangeable judges producing the same verdict shape: offline rule-based judge (credential-free) and live model judge, including via Cortensor Router / Cortensor Portal (hosted, experimental; needs team access).
- Hash-chained receipts (`receipts.jsonl`): listing hash, facts hash, verdict, provider, model, mode, previous receipt hash, receipt hash — re-verifiable offline with `python screen.py verify`.
- No silent fallback: a live run that does not return the typed verdict fails loudly, and receipts record `mode: "live"` only for genuine model verdicts.
- Example listings (`examples/scam-listing.json` → `HIGH_RISK`, `examples/legit-listing.json` → `CLEAR`) and 21 unit tests.
- Community listing docs in this repository: `apps/screenreceipt/README.md`, `STATUS.md`, `RELEASE.md`, and the root `PROJECTS.yml` entry.

## How to use

- Update this file with each new release.
- Follow semantic versioning and keep a changelog of all user-facing changes.
