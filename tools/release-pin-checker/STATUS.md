# Status

Active, v0.2.0. Source: [github.com/emilhuseyn/release-pin-agent](https://github.com/emilhuseyn/release-pin-agent)

- Tested on Windows 11 with Python 3.13, OpenMinion 0.1.27 and a local `qwen/qwen3-4b` in LM Studio, on 17 Dec 2026:
  15 turns, 30 of 30 tool calls succeeded; transcripts and SDK event timelines in [`runs/`](runs/).
- Known issues in OpenMinion that affect it: the closure judge fails about one turn in four on this model
  (openminion#1119, #1152); `agent.py` reports it, confirms the report on disk and exits 1. The #797 session bug we
  reported is fixed in 0.1.27; a leftover `recovery_failed` warning is described in the README.
- Known limits of the scan: URLs built from a version variable are not expanded (verdict `NO DOWNLOAD FOUND`), at most
  200 build files per ref, an asset counts as used only when its full release URL appears.
- No new features planned for the hackathon; next would be expanding Make and shell variables in URLs.
