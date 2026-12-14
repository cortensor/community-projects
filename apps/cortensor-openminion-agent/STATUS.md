# Status

Submitted for Cortensor Hackathon #5.

- DoraHacks build: https://dorahacks.io/build/54375
- Source repository: https://github.com/jekisihabudin/cortensor-openminion-agent
- Demo video: https://youtu.be/cpjocPaFFc4 (75.6s, English narration + subtitles)
- Verified end-to-end run: 9 Dec 2026 with the included Gemini free-tier
  config (`agents-gemini.json`); produced a cited brief with 4 key points
  and 5 real source URLs (see `output/`).
- Honest status: the default keyless config (`agents.json`) is wired but
  not yet verified live; Cortensor Portal/Router not tested (needs access).
- Offline tests: 53/53 (`python3 -m unittest discover -s tests -v`).
- License: Apache-2.0.
