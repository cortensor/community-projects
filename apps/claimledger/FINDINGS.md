# Findings

These observations come from the ClaimLedger implementation, verified live runs, and offline SDK-boundary tests against OpenMinion 0.1.25.

## 1. Fluent extraction can preserve a false premise

An atomic claim can be grammatically clean while conflicting with its cited source. Numeric quantities and negation need explicit checks; paraphrase detection alone is insufficient for an auditable result.

ClaimLedger keeps extraction separate from deterministic comparison. The verified numeric run extracted `The trial enrolled 240 participants.` and cited source text stating `180 participants`, producing `contradicted` at `0.7` with `numeric_mismatch`.

**Product implication:** show the exact claim, evidence ID, signal, and rationale. A confident prose summary without those fields is not an audit trail.

## 2. Unrelated contradiction signals create false positives

A negation or number elsewhere in a source can be irrelevant to the claim. Direct contradiction detection without a relevance gate rejects unrelated evidence.

ClaimLedger computes Jaccard overlap and claim coverage, then requires `max(overlap, coverage) >= 0.3` before numeric, negation, or antonym signals count as contradictions. This threshold is a transparent heuristic, not a semantic model.

**Product implication:** publish the relevance values and threshold so reviewers can inspect why a signal counted.

## 3. Review evidence must preserve history

A new source can reverse an earlier verdict. Overwriting the old result hides the reason for the change.

The verified symptom audit was `supported` at `1.0`. A linked review added `The treatment did not reduce symptoms in the enrolled group.` and returned `contradicted` at `0.7` through `negation_mismatch`. The review artifact records the original audit in `parent_audit_id`.

**Product implication:** revisions should be linked records with their own evidence snapshots, not destructive edits.

## 4. Closure failure after a write is not a failed write

The SDK-boundary reproduction showed that an unavailable closure judgment can surface after `persist_audit` has already produced a valid artifact. Treating every closure exception as a failed write causes duplicate side effects and misleading retries.

ClaimLedger checks the destination first. A complete matching artifact is accepted. A missing artifact permits a bounded retry with a fresh session ID. Exhausted retries raise an error and do not report success.

**OpenMinion feedback:** closure status and tool side effects need independent verification at application boundaries. Callers should not infer filesystem state from a closure exception alone.

## 5. Approval needs data equality, not only a tool name

An approval callback that checks only `tool_name == "persist_audit"` can approve a changed output path or altered audit payload.

ClaimLedger builds the expected argument dictionary from the validated artifact and resolved destination. The callback requires exact dictionary equality and `approved=True`. The caller then reloads the file and compares the entire artifact.

**Product implication:** authorization should bind permission to the action and its data.

## 6. Lexical support is not factual truth

The verified symptom run returned `supported` at `1.0` because the evidence sentence exactly matched the extracted claim. That score establishes lexical identity under the heuristic, not independent confirmation of the underlying medical statement.

Every artifact carries limitations, and the CLI prints a rationale that states the boundary.

**Product implication:** use `supported` as an internal evidence classification and keep human review in consequential workflows.

## 7. Test providers need explicit session attribution

OpenMinion 0.1.25 did not include a session ID in the scripted HTTP request payload or headers. A provider keyed only by request content can mix extraction and persistence attempts or make retries share stale state.

The test fixture uses the active `Agent` session stack to attribute each request. Retry attempts receive distinct session IDs from the production code.

**OpenMinion feedback:** request-level session metadata would simplify provider instrumentation, retry isolation, and trace correlation.

## Scope of these findings

No upstream issue numbers, vendor acknowledgments, or production vulnerabilities are claimed. These are implementation findings and product feedback from an authorized hackathon build.
