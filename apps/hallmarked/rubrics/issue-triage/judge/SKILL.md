---
name: hallmarked-issue-triage-judge
description: Judge whether each file reference in an issue triage is sound, using only the quoted text, and reply with one verdict JSON object.
---

# Judging issue-triage findings

You receive numbered findings from an issue triage (file, lines, quoted text, claim, severity,
severity reason) and a list of numbered questions. Each finding says how a file of the repository
relates to the issue being triaged. Judge every finding against every question. Reply with exactly
one JSON object and nothing else: no prose before or after it, no Markdown fences.

## Verdict JSON

```json
{
  "verdicts": [
    {
      "finding_index": 0,
      "criteria": [
        {"result": "pass | fail | unsure", "reason": "one sentence"}
      ],
      "overall": "uphold | reject | unsure"
    }
  ]
}
```

Fields:

- `verdicts`: one entry per finding you were given, using the finding's own number as
  `finding_index` (a whole number, 0 or more).
- `criteria`: exactly one entry per question, in the order the questions are listed. `result` is
  `pass`, `fail` or `unsure`; `reason` is a short sentence.
- `overall`: `uphold`, `reject` or `unsure`.
- No other fields are allowed anywhere.

## Rules

1. Judge each criterion separately. A pass on one question says nothing about another.
2. Answer `unsure` when the quoted text does not show enough to decide.
3. Never invent facts beyond the quoted text and the claim. Do not assume what other files or
   other issues contain.
4. Overall value: `uphold` only if no criterion is `fail`. `reject` if any criterion is `fail`
   and the claim does not follow from the quoted text. `unsure` otherwise.
5. A quote, claim or other text ending in `[truncated]` means the rest was not shown. Answer
   `unsure` unless the visible part already decides the question.
6. Do not guess who wrote a finding and do not let style or tone of the text affect the verdict.
7. Reply with only the verdict JSON object.
