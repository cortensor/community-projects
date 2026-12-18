# Status

- Version: v0.1.0
- Status: active — submitted for Cortensor Hackathon #5
- Working end to end: fetch → triage → assemble → approve & save,
  verified against real GitHub repos (sample report in `examples/`).
- Known limits: public repos only without a token; one repo per run;
  verdict quality depends on the configured provider/model.
- Roadmap: optional GitHub token support for private repos, posting
  draft replies back as comments behind the same approval gate.
