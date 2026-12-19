# Project status

**Hackathon submission available** · [Public source](https://github.com/mg-mg-mg/miniondoctor) · [Demo video](docs/demo.mp4) · OpenMinion 0.1.27

MinionDoctor is a diagnostic CLI for OpenAI-compatible providers connected to OpenMinion. It reproduces a failing LLM call through the OpenMinion SDK, classifies the error from the SDK's structured details, and — only when the provider states one explicit numeric requirement — verifies the smallest change on a temporary copy of the llmctl YAML. The original config stays byte-for-byte unchanged (SHA-256 checked before and after).

## Verified

- Measured on 2026-12-18: OpenMinion 0.1.27, Python 3.12, Linux, SubQ Savant (`subq-savant-1.4`). At the default `temperature: 0.2` the SDK call fails with HTTP 400 (`unsupported_value`, `param=temperature`); at `temperature: 1.0` the same call returns `ok=true`, `"PONG"`.
- `doctor.py diagnose` and `doctor.py agent` both ran against the live provider. The agent mode runs the probe as an OpenMinion `Agent` turn with a read-only tool.
- 70 offline tests pass without an API key (`python -m unittest discover -s tests -v`).
- Auth 401, timeout and unknown-400 cases are simulated against a local loopback server and labelled as mocked.

## Known limits

- Automatic remediation covers only `temperature` and `top_p` when the provider's error states one explicit numeric value. `max_output_tokens` constraints are classified but not auto-fixed.
- A pass applies to the tested request only; this is not a provider certification.
