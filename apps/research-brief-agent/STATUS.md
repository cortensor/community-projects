# Status — Research Brief Agent

- **Version:** 0.1.0 (Hackathon #5 submission, 19 Dec 2026)
- **SDK:** `openminion==0.1.22`, Python 3.11+ (tested on 3.12.3)
- **State:** working end-to-end. Demo run 16 Dec 2026: 5 findings, 5/5
  locally verified SUPPORTED. `openminion doctor --check-turn`: 24 OK /
  3 warn / 0 fail.
- **Known limits:** typed synthesis occasionally fails validation after long
  tool trajectories (mitigated by the two-stage split; failures surface
  visibly with raw text preserved, exit code 2). Portal/Cortensor models
  not exercised (no Portal access for this solo entry; provider block can
  be re-pointed without code changes).
- **Source:** https://github.com/kustantograndius/cortensor-research-brief
- **BUIDL:** https://dorahacks.io/build/54858
- **Demo:** https://vimeo.com/1255687050 (2:53)
