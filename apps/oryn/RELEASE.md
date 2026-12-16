# Release notes

## v1.0.0 (Hackathon #5 submission)

- Oryn: compares two responses from one endpoint, an OpenMinion agent proposes one strict rule, a person approves it, plain Python checks every item.
- Rule suites (`python -m oryn.suite`): rerun confirmed rules without a model.
- Provider matrix across three Groq models, keyless reproductions of SDK findings, an approval-gated proposer example.
- Runs on `openminion==0.1.24`; the matrix and probes were also run on 0.1.25 and 0.1.26.
