# OpenMinion SDK workflow

1. Triage (deterministic, no model): `triage()` classifies each issue
   (security, bug, feature, question, task), scores severity 0 to 100
   with a transparent additive model, fingerprints titles to detect
   duplicates, and marks release blockers at severity 70+.
2. Report: `report()` renders the ranked table and the ship verdict.
   This is the decision surface; nothing downstream can change it.
3. Explanation (OpenMinion): with `--openminion`, `OpenMinionRunner`
   sends the structured triage rows as JSON in one prompt to
   `openminion --config <path> run "<prompt>"` and prints the reply
   under "OpenMinion explanation". Sessions, tools, permissions and
   memory are OpenMinion's; QA Sentinel grants the model no tools and
   executes nothing from its output.
4. Degradation: any OpenMinion failure (missing binary, config error,
   provider error, timeout at 120s) is reported on stderr and the
   deterministic report stands, exit code 0.

Setup used for the recorded demo:

```bash
pip install "openminion==0.1.27"
openminion config init --provider echo
python3 qa_sentinel.py --openminion
```

Swap the echo provider for a real provider or Cortensor Portal in the
same config and step 3 becomes model-written with no code change.
