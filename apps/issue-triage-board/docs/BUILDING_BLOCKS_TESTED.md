# Building Blocks Tested in `issue-triage-board`

| Block                     | Used? | How / Configuration                              | Worked? | Rough edges / Bugs |
|---------------------------|-------|--------------------------------------------------|---------|--------------------|
| **Agent execution**       | ✅    | `Agent.run(..., timeout_seconds=240)` per issue | ✅      | Default 90 s timeout too low; required per‑run override. |
| **Model / Provider**      | ✅    | Groq `gpt-oss-120b`, Gemini `flash-lite`, OpenRouter `nemotron` | ✅ (all) | • Gemini: closure‑judge returns “[act] closure judgment unavailable; turn marked unverified”.<br>• Groq: “I could not safely update the task conditions”. |
| **Tools**                 | ✅    | `fetch_issues` (opt‑in via `--tools-proof`), `save_report` (dangerous) | ✅ (save_report) | `fetch_issues` consistently fails or times out on free providers → made optional. |
| **Permissions**           | ✅    | `min_scope=READ_ONLY` for fetch, `dangerous=True` for save | ✅ | Approval callback must be attached to `Agent.run`, not `Agent(...)`. |
| **Sessions**              | ✅    | Single `session_id` passed to all `Agent.run` calls | ✅ | None observed. |
| **Memory**                | ✅    | JSON diff computed after each issue turn | ✅ | None observed. |
| **Structured output**     | ✅    | Pydantic schema `IssueTriaged` enforced | ✅ (after retry) | Occasionally model returns internal JSON (`{"task_update": {...}}`) → validation fails; one retry per issue fixes it. |
| **Diagnostics / Doctor**  | ❌    | Not used (manual prints only) | N/A | N/A |
| **Skills / Delegation**   | ❌    | Not used | N/A | N/A |
| **Sub‑agents**            | ❌    | Not used | N/A | N/A |
| **Memory bundle (app‑side)**| ❌  | Not used | N/A | N/A |

## Notable bugs & repro steps

### 1. Closure‑judge failure on free providers
- **Symptom**: After an Agent turn the SDK reports `turn marked unverified` (Gemini) or `I could not safely update the task conditions` (Groq).
- **Repro**: Run `triage_board.py` with default provider (free tier) and more than 2 issues; the per‑issue turn triggers the closure judge.
- **Work‑around**: Keep each issue in its own turn (already done) and increase `timeout_seconds` to 240 s.

### 2. `NO_PROXY` IPv6 parsing crash
- **Symptom**: Provider call raises `ProviderError InvalidURL invalid port ':1]'`.
- **Repro**: Set environment variable `NO_PROXY="[::1]"` before running the CLI.
- **Work‑around**: Use `NO_PROXY=localhost,127.0.0.1` (no brackets).

### 3. Structured output leakage (`task_update`)
- **Symptom**: Model returns `{"task_update": {...}}` instead of the expected schema fields.
- **Repro**: Occasionally on the first turn for a given issue with Groq.
- **Work‑around**: Validation step catches the mismatch and triggers a single retry; the second attempt returns correct schema.

### 4. `fetch_issues` tool timeout
- **Symptom**: Forced tool turn for `fetch_issues` either times out or returns a closure‑judge error.
- **Repro**: Run with `--repo owner/name` on free providers without `--tools-proof`.
- **Work‑around**: Use the offline fixture (`--fixture`) or enable `--tools-proof` only when a reliable provider is configured.
