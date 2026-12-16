# Demo video script (target 2-3 minutes, real model-backed run)

Record a terminal, no cuts during the run itself.

1. (0:00) Title card / voice: "TriageDesk - issue triage on the OpenMinion
   0.1 Python SDK, Cortensor Hackathon #5."
2. (0:10) Show `requirements.txt` (`openminion==0.1.27`) and
   `pip install -r requirements.txt` already done in `.venv`.
3. (0:25) Show provider config without secrets:
   `openminion setup --list-providers` (Groq / Cortensor Portal / Ollama),
   then state the demo provider + model actually configured.
4. (0:40) Show `app.py` briefly: `Agent`, `@tool` read-only tools,
   `forced_tools`, Pydantic `output_type`, `session_id`, fail-closed
   approval callback. One sentence each.
5. (1:00) Run `./run.sh` live. Narrate while it runs: model must call
   `score_issue` + `find_similar` first; verdict is typed JSON.
6. (when done) Walk the output: type/severity/labels, missing repro info,
   possible duplicate, first-reply draft, `session_id`/`run_id` on stderr,
   and the follow-up turn answer from the same session.
7. (last 20s) Honest notes: echo provider is wiring-only and was not used
   for the demo run; Portal/Gemma4 not tested (no access, optional);
   point to BUILDING_BLOCKS_TESTED.md and WHAT_WE_LEARNED.md.

Rules: show the real terminal output, do not edit numbers, state the exact
provider/model on screen, keep total length between 1 and 5 minutes.
