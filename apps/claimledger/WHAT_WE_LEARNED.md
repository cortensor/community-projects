# What we learned

## Model output is a proposal

The useful SDK boundary was typed extraction. OpenMinion returns one atomic claim, while Python retains authority over evidence selection, scoring, status, confidence, rationale, and persistence. Keeping those responsibilities separate made the failures testable.

## A permission check must cover the payload

Checking the tool name was not enough. The approval callback also verifies the exact audit, resolved output path, and `approved=True`. That closes the gap between approving a write and approving different data.

## A tool result is not the same as a completed run

The most important SDK lesson was separating tool side effects from closure judgment. A write can succeed before closure fails. Reloading and comparing the artifact gives the caller a reliable outcome; retrying blindly does not.

## Retry state must be isolated

A bounded retry with the same session can inherit stale provider state. Fresh session IDs per attempt made the scripted tests deterministic and reflected how a real provider should separate attempts.

## Deterministic evidence earns trust through visible limits

ClaimLedger does not attempt to prove truth. It records source hashes, stable evidence IDs, exact signals, and explicit limitations. The review flow demonstrates that new evidence can change a verdict without erasing history.

## Reproducibility requires mode labels

The offline demo and replay paths are useful because they need no credentials. They are only trustworthy when artifacts state `evidence_mode: replay` and `model_run: false`. The live artifacts remain separate and preserve `model_run: true`.

## Demo production belongs in the repository

The checked-in video, slide sources, narration, renderer, and reference frames make the submission inspectable. Splitting the renderer into modules kept every source file below 300 lines without changing the decoded pixels.
