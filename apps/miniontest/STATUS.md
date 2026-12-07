# Project Status – MinionTest

**Maintainer:** @Cezar-Tosta
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)
**Standalone repo:** https://github.com/Cezar-Tosta/miniontest

---

## ✅ Current State

- Spec-first test-writing agent on `openminion==0.1.25`: WRITE → RUN (pytest) → TRIAGE → VERIFY → FIX → REPORT
- Every file write gated by OpenMinion's `approval_callback`
- Oracle benchmark (v5, OpenAI gpt-4.1-mini): seeded bug found in 9/10 runs, 6/10 with zero false positives
- 17 offline unit tests; 12 SDK findings documented in `FINDINGS.md`

## 🔧 Next Steps

- Run on the Cortensor Portal provider once access is available
- Support multi-argument docstring examples in the example guard

## 🐞 Known Issues

- Model arithmetic still causes occasional false positives (see `bench/SUMMARY.md`)
- Tested on Windows 11 only
