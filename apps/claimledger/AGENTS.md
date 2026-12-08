# ClaimLedger contributor guide

## Overview

ClaimLedger is a local-first adversarial claim verifier built on OpenMinion 0.1.25.
A model extracts and plans; deterministic Python tools read cited local snapshots,
score lexical support, detect direct contradictions, validate references, and
atomically persist an audit only after operator approval. It is not a fact-checker.

## Exact commands

Run these from the repository root with the project's Python 3.11+ environment active:

```bash
python -m pytest -q
python -m claim_ledger demo
python -m claim_ledger demo --approve
python -m claim_ledger audit --claim "The therapy works for every diagnosed patient." --source fixtures/demo/source.txt --output runs/audit.json --replay fixtures/demo/capture.json --approve
python -m claim_ledger ledger --audit runs/audit.json --output runs/ledger.jsonl
python -m claim_ledger review --audit runs/audit.json --source fixtures/live/symptom_counterevidence.txt --output runs/review.json --replay fixtures/demo/capture.json --approve
```

`demo` and `--replay` are offline and never call a model. A live audit needs an
operator-provided OpenMinion configuration; pass `--config`, `--agent`, and
optionally `--model`. Credentials belong in the provider environment, never here.

## Conventions backed by the implementation

Read/scoring tools must be declared side-effect free:

```python
@tool(min_scope="READ_ONLY", idempotent=True)
def score_claim_evidence(claim: str, evidence: list[dict[str, object]]) -> dict[str, object]:
    """Score lexical support and explicit contradiction signals."""
    return score(claim, [EvidenceSentence.model_validate(row) for row in evidence])
```

The persistence tool is a bare `@tool` write. `Agent.run(...,
approval_callback=...)` grants it only when the operator approved and
`args["approved"] is True`. All JSON artifacts use schema validation followed by
a same-directory temporary file and `os.replace`. Keep every source file below
300 lines and all committed text in English.

## Boundaries

- Use only deterministic local evidence tools: no web, search, or remote evidence.
- Never treat lexical overlap as semantic entailment or proof of truth.
- Never log or commit credentials, provider responses containing secrets, or
  pre-existing private runtime directories.
- Tests must not call the network or require API keys.
- Replay must set `evidence_mode="replay"` and must not claim a live model run.
- The model may propose an atomic claim, but it cannot choose final evidence,
  status, confidence, rationale, or persistence success.

## Dependencies, configuration, and errors

Dependencies are pinned in `pyproject.toml`: Python 3.11+, `openminion==0.1.25`,
Pydantic v2, and pytest. Live mode uses the public `Agent` API and the operator's
OpenMinion config. Replay mode needs neither config nor credentials.

Handle `ProviderError`, `TurnTimeoutError`, and `AgentOutputValidationError`
separately. Invalid evidence references, invalid scores, malformed replay files,
and failed/denied persistence are hard errors; never silently write a partial
verdict. See `README.md` for artifact schemas and limitations.
