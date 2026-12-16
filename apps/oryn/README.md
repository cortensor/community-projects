# Oryn

**Your API returns 200. Does it still work?** Oryn compares two JSON responses from the same endpoint. You describe what must stay true in one sentence, an OpenMinion agent proposes one strict rule (`exists`, `type` or `equals`), you confirm it, and plain Python checks every item and reports the JSON path of each item that broke.

- Source repository (full code, tests, evidence): https://github.com/SannyDermawan/Oryn
- Demo video (2:32): https://youtu.be/X9Pf6O-rv8A
- OpenMinion: `openminion==0.1.24` (also checked on 0.1.25 and 0.1.26). Model: Groq `qwen/qwen3.8-27b`.

## Run it

Requirements: Python 3.11+, Node 24+, a free Groq API key. Full instructions: [Try it in two minutes](https://github.com/SannyDermawan/Oryn#try-it-in-two-minutes).

```powershell
git clone https://github.com/SannyDermawan/Oryn; cd Oryn
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[anchor,dev]"
cd frontend; npm ci; npm run build; cd ..
```

Then follow the repository README to add your key and start the app. The agent step needs a model key; the rule check and the rule suites (`python -m oryn.suite run examples/suites/tasks.json`) run without one.

## Where each checklist item lives

| Item | Where |
|---|---|
| Public repository and README with setup and run instructions | https://github.com/SannyDermawan/Oryn |
| Short explanation of the OpenMinion SDK workflow | [OpenMinion SDK workflow](https://github.com/SannyDermawan/Oryn#openminion-sdk-workflow) |
| One working example | Task #42, [Live results](https://github.com/SannyDermawan/Oryn#live-results) |
| 1-5 minute demo video | https://youtu.be/X9Pf6O-rv8A |
| Building Blocks Tested | [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) |
| What We Learned | [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) |
| Bug reports with reproduction | [Findings](https://github.com/SannyDermawan/Oryn/blob/main/docs/SDK-FINDINGS.md): [openminion#1164](https://github.com/openminion/openminion/issues/1164), [#1165](https://github.com/openminion/openminion/issues/1165) |

MIT licensed, see [LICENSE.md](LICENSE.md).
