# Project Status – MinionTest

**Maintainer:** @Cezar-Tosta
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)
**Standalone repo:** https://github.com/Cezar-Tosta/miniontest

---

## ✅ Current State

- Spec-first test-writing agent on `openminion==0.1.25`: WRITE → RUN (pytest) → TRIAGE → VERIFY → FIX → REPORT
- Every file write gated by OpenMinion's `approval_callback`
- Oracle benchmark (v7, 4 modules x 5 runs, OpenAI gpt-4.1-mini): seeded bug found in 19/20 runs, 16/20 with zero
  false positives (3 false positives in total)
- Offline replay demo: `--replay demo/pricing` runs a recorded real run with no API key and no network
- 36 offline unit tests, run by CI on Ubuntu and Windows; 12 SDK findings documented in `FINDINGS.md`

## 🔧 Next Steps

- Run on the Cortensor Portal provider once access is available
- Support multi-argument docstring examples in the example guard

## 🐞 Known Issues

- Model arithmetic still causes occasional false positives (see `bench/SUMMARY.md`)
- Live runs made on Windows 11 only; CI covers the offline tests on Ubuntu and Windows; macOS not exercised
- The example guard does not read multi-argument examples yet; this caused the one v7 miss (billing)
