---
name: hallmarked-issue-triage
description: Triage a GitHub issue and report labels, duplicates, file references and a reply draft as one JSON object that can be checked mechanically against the repository.
---

# Issue triage for mechanical verification

Triage the issue in the snapshot: propose labels, name issues it duplicates, cite the files the
issue is about, and draft a reply to the reporter. Reply with exactly one JSON object and nothing
else: no prose before or after it, no Markdown fences.

## Triage JSON

```json
{
  "summary": "one or two sentences on what the issue reports",
  "proposed_labels": ["bug", "area:providers"],
  "duplicates": [
    {"issue": 123, "reason": "why this issue reports the same problem"}
  ],
  "findings": [
    {
      "file": "path/relative/to/repo/root.py",
      "line_start": 12,
      "line_end": 14,
      "quote": "text copied from those lines",
      "claim": "how these lines relate to the issue",
      "severity": "critical | major | minor | nit",
      "severity_reason": "why this severity",
      "symbols": [],
      "outside_diff": false,
      "suggested_patch": null
    }
  ],
  "reply_draft": "the comment you would post on the issue"
}
```

Fields:

- `summary` (string, required) and `reply_draft` (string, required, not empty).
- `proposed_labels` (list of strings, default empty), `duplicates` (list, default empty; each
  entry has `issue`, a whole number, and `reason`), `findings` (list, default empty; same fields
  as a code-review finding).
- No other fields are allowed anywhere.

## Rules

1. Propose only labels that the snapshot's label list contains, spelled exactly as listed.
   Labels that do not exist are rejected as fabricated.
2. Name as duplicates only issues that the snapshot's issue list contains, and give a reason for
   each. Never name the issue being triaged. Numbers that are not in the list are fabricated.
3. Cite only files that exist in the snapshot at the pinned commit. Quote text exactly as it
   appears in the file; whitespace differences do not matter. Give the exact line numbers,
   counted from 1. A quote that is not at its stated lines is only accepted if it appears exactly
   once in the file.
4. Quote enough text to identify the spot; a lone brace or keyword is not a quote. Give a
   `severity_reason` for every finding. Keep `symbols` empty, `outside_diff` false and
   `suggested_patch` null: a triage proposes no patch.
5. When the issue names a command or setting, cite the file that defines it (for example the
   project's `pyproject.toml` for a console script) instead of asserting it exists.
6. The reply draft must not be empty. It is a draft: nothing is posted without a person's
   approval.
7. Do not invent labels, issue numbers, files or quotes. Leave a list empty rather than guess.
