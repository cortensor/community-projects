# Project status

Status: active hackathon submission

## Working

- Offline three-claim demo with optional atomic persistence
- Offline captured-extraction replay
- Live OpenMinion extraction and approved SDK-backed persistence
- Numeric, negation, and antonym contradiction checks with relevance gating
- Linked counterevidence review
- JSONL ledger with locking and deduplication
- Offline regression suite: 33 passed
- Demo video: 222.166667 seconds, 1920 x 1080, H.264/AAC
- Renderer: ten slides pixel-identical after the module split; every source below 300 lines

## Verified live results

| Run | Status | Confidence |
|---|---|---:|
| Numeric mismatch | contradicted | 0.7 |
| Symptom lexical support | supported | 1.0 |
| Counterevidence review | contradicted | 0.7 |

## Known limits

- Lexical support does not prove factual truth or semantic entailment.
- Evidence is limited to local operator-supplied snapshots.
- Relevance and contradiction rules are narrow heuristics.
- Live runs depend on the operator's provider availability and closure behavior.
- No web research, external fact-checking, or production deployment is included.

## Public links

- Repository: https://github.com/senastor/claimledger
- Demo: `artifacts/claimledger-demo.mp4`
- Evidence: `EVIDENCE.md`
