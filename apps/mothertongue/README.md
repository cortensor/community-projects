# MotherTongue

**Setup help for first-time AI builders, in their own language.**
Cortensor Hackathon #5 entry by Blessing Idolor ([@Blobis607](https://github.com/Blobis607)). A community project, not an official Cortensor or OpenMinion repository.

- **Source code:** https://github.com/Blobis607/mothertongue
- **Demo video (66 s):** https://github.com/Blobis607/mothertongue/blob/main/MotherTongue-demo.mp4
- **Building Blocks Tested and What We Learned:** [FINDINGS.md](https://github.com/Blobis607/mothertongue/blob/main/FINDINGS.md)

## What it does
A small OpenMinion 0.1 agent that checks a beginner's setup (Python version, virtual environment, OpenMinion installed, API key present), explains each result in plain English or in Yoruba, Igbo, Hausa or Swahili (always with an English copy), and asks before writing anything.

## OpenMinion workflow
1. `run_checks()` reads the setup (never the key's value).
2. An OpenMinion `Agent` gets two tools: `check_setup` (`min_scope="READ_ONLY"`) and `save_report` (`dangerous=True`).
3. The model calls `check_setup`, explains each result, then asks to call `save_report`.
4. `approval_callback` shows the explanation and asks `Allow it? [y/N]`; the file is written only after `y`.
5. `OPENMINION_HOME` and `OPENMINION_DATA_ROOT` keep all OpenMinion data inside the project folder.

## Working example
Real run on 19 Dec 2026 in a GitHub Codespace with Groq `openai/gpt-oss-120b`, in English and Yoruba (screenshots in the video). Offline tests: `python tests/test_checks.py` runs 8 broken setups (8/8 pass).

Run it (in a Codespace, nothing installed locally):

    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python helper.py                       # demo, no model
    read -rs GROQ_API_KEY && export GROQ_API_KEY
    python helper.py --provider groq --lang yo

## Main findings
- **OpenMinion 0.1.26 ignored the agent's `model` for Groq:** every request used the provider default `llama-3.3-70b-versatile` (HTTP 404 for this account). Reproduced with a local stand-in server; setting `providers.groq.model` fixes it.
- **Waiting for human approval counts toward `timeout_seconds`**, ending a run with `TurnTimeoutError` at the prompt.
- A real beginner's first hour: Windows "Python was not found", a one-letter typo, a Codespace stuck on "Setting up", and new terminals forgetting the virtual environment and key.
- Yoruba output had underdots but almost no tone marks, matching published IrokoBench-era warnings. Not yet rated by a fluent speaker.

## Honest limits
No Portal or Gemma4 access, so the Cortensor provider is untested. Built with AI help (Claude). Dependencies: `openminion==0.1.26` only.
