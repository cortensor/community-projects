# Project Status - PinBump

**Maintainer:** @rimurut12x-droid
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)
**Standalone repo:** https://github.com/rimurut12x-droid/pinbump

---

## Current State

- OpenMinion upgrade advisor on `openminion==0.1.25`: deterministic scan and CHANGELOG join, analyst `Agent` with read-only tools and typed `Verdict`, skeptic `subagent`, approval-gated `write_pin`
- Demo fixture `examples/legacy-app` pinned at 0.1.18
- Offline unit tests; SDK findings in `FINDINGS.md`

## Next Steps

- Run on the Cortensor Portal provider once access is available
- Match behaviour changes that do not name an imported API (agent-loop defaults)
- Support other packages whose changelogs carry version headings

## Known Issues

- Matching is name-based; `--plan` shows exactly which entries were considered
- Tested on macOS (Apple Silicon), Python 3.12
