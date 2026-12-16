# What We Learned — TokenGuard Minion

Full write-up with reproductions: `SDK_FEEDBACK.md` in the source repo (https://github.com/Klowor2002/tokenguard-minion). Headlines:

- The freshness verifier only sees dated evidence inside structured tool outputs — string results are invisible to it, and the refusal it produces names neither cause nor fix. Workaround: tools always return dicts.
- The `task_update` entry envelope silently excludes weaker models; the failure surfaces two stages later as an `output_type` validation error, masking the real cause. Surfacing the `reason_code` would fix diagnosability.
- `output_type` coercion discards the informative field-level error when the extracted-object validation fails.
- A tool-less subagent can return a runtime block notice as a completed result — indistinguishable from content without sanity checks.
- Free-tier provider limits (Groq TPM, Gemini daily quota) sit below the runtime's needs; a `doctor`-level warning would close most of the gap.
- What worked genuinely well: the typed error taxonomy, `approval_callback` + `forced_tools` + dangerous tools (a real gate, not decoration), `subagent()` delegation, session ids and per-run diagnostics, and `openminion doctor` as a trustworthy baseline.
