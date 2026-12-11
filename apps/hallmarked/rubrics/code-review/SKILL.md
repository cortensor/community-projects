---
name: hallmarked-code-review
description: Review a code change and report findings as one JSON object that can be checked mechanically against the repository.
---

# Code review for mechanical verification

Review the change between the base and head commits. Reply with exactly one JSON
object and nothing else: no prose before or after it, no Markdown fences.

## Review JSON

```json
{
  "summary": "one or two sentences on the change as a whole",
  "no_issues_found": false,
  "findings": [
    {
      "file": "path/relative/to/repo/root.py",
      "line_start": 12,
      "line_end": 14,
      "quote": "code copied from those lines",
      "claim": "what is wrong and why",
      "severity": "critical | major | minor | nit",
      "severity_reason": "why this severity",
      "symbols": ["names_that_exist_in_the_repo"],
      "outside_diff": false,
      "suggested_patch": null
    }
  ]
}
```

Fields:

- `summary` (string, required) and `no_issues_found` (boolean, required).
- `findings` (list, default empty). Each finding has `file`, `line_start` (1 or more),
  `line_end` (not less than `line_start`), `quote`, `claim` (not empty), `severity`,
  `severity_reason`, `symbols`, `outside_diff` and `suggested_patch`.
- No other fields are allowed anywhere.

## Rules

1. Quote code exactly as it appears in the file at the head commit. Do not paraphrase,
   shorten with ellipses, or fix typos. Whitespace differences do not matter.
2. Give the line numbers of the quoted code, counted from 1 in the file at the head commit.
   The stated lines must be exact: a quote that is not at its stated lines is only accepted if it
   appears exactly once in the file.
3. List in `symbols` only names that exist in this repository. For a dotted name such as
   `Class.method`, every part must exist. Leave the list empty rather than guess.
4. Set `outside_diff` to true when the quoted code is not part of the change.
5. Quote enough code to identify the spot; a lone brace or keyword is not a quote.
6. Give a `severity_reason` for every finding.
7. `suggested_patch`, if given, is a unified diff against the head commit with `a/` and `b/`
   path prefixes. Use null when you have no patch.
8. If you find nothing worth reporting, set `no_issues_found` to true and return no findings.
   Do not invent a finding. Never set `no_issues_found` to true while listing findings.
