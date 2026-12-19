# Project Status

## Current Status: Active

**Last Updated:** 2026-12-19

**Version:** v0.1.0

**Owner:** [@GHEA12](https://github.com/GHEA12)

**Source repository:** https://github.com/GHEA12/screenreceipt

**Demo video:** https://youtu.be/mXC3yngCe7E

## Summary

ScreenReceipt is a working scam-screening agent for marketplace listings, rental ads, and job offers, built on the OpenMinion 0.1 Python SDK for Cortensor Hackathon #5. Five deterministic fact checks collect the evidence, a judge (offline rule-based, or a live model including via Cortensor) returns a typed verdict over those facts only, and every run appends a hash-chained receipt that can be re-verified offline.

## What's working

- Five deterministic checks: red-flag phrases, off-platform contact lures, urgency language, price anomalies, and missing/inconsistent details.
- OpenMinion integration: checks registered as run-scoped, read-only, idempotent tools; durable session; typed `ScreenVerdict` output in live mode.
- Offline (mock) mode with no credentials, plus live mode through the configured OpenMinion provider — Cortensor Router / Cortensor Portal (hosted, experimental; needs team access).
- Hash-chained receipts in `receipts.jsonl` with offline chain verification (`python screen.py verify`); no silent fallback from live to mock.
- Example listings: the scam example returns `HIGH_RISK`, the legit example returns `CLEAR`, as shown in the demo video.
- 21 unit tests covering the fact checks, judge thresholds and fact/verdict consistency, and receipt chaining/verification.
- Live-run proof: legit-listing live run recorded with receipt b9eb59a45c44.

## Known limitations

- A screening aid, not a guarantee of safety; verdicts are only as good as the listing text and reference data provided.
- Live Cortensor Portal access is experimental and needs team access; offline mode is the credential-free path.
- No hosted/public deployment yet — the agent runs locally from the source repository.
- Building-block rough edges found during bring-up are documented in `BUILDING_BLOCKS.md` in the source repository.

## Roadmap

- [ ] Hosted demo so listings can be screened without a local setup.
- [ ] More listing categories and reference-price sources for the price-anomaly check.
- [ ] Additional languages for red-flag, urgency, and off-platform-contact detection.
- [ ] Receipt export/sharing format for third-party audit.

## How to use

Update this file when the project's status, version, or roadmap changes.
