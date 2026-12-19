# Real Model Run Transcripts (`openminion==0.1.27`)

Captured from live end-to-end executions against public GitHub API + OpenAI-compatible inference endpoint (`cn:hy4flash-free`).

---

## Case 1 — Contested Bounty (`Feel-ix-343/markdown-oxide #274` -> `SKIP`)
- **GitHub API**: `GET https://api.github.com/repos/Feel-ix-343/markdown-oxide/issues/274` -> `HTTP 200 OK`
  - `state`: `open`
  - `comments`: `27`
  - `competition_signals` (`/attempt`, `/claim`, PR bots): `16`
- **OpenMinion Runtime**: `run_id=47c088086beb4493a26182bac3571408`, `POST /v1/chat/completions` -> `HTTP 200 OK`
- **Verdict Source**: `LLM (Parsed JSON)`
- **Validated Output**:
```json
{
  "repo": "Feel-ix-343/markdown-oxide",
  "issue_number": 274,
  "verdict": "SKIP",
  "competition_level": "HIGH",
  "summary": "The issue is open, but competition is high with 27 comments and 16 competition signals. Per the rules, high competition warrants SKIP."
}
```

---

## Case 2 — Uncontested Open Bug (`Feel-ix-343/markdown-oxide #541` -> `GO`)
- **GitHub API**: `GET https://api.github.com/repos/Feel-ix-343/markdown-oxide/issues/541` -> `HTTP 200 OK`
  - `state`: `open`
  - `comments`: `0`
  - `competition_signals`: `0`
- **OpenMinion Runtime**: `run_id=128f6b4dba1b4b988712325554a0159c`, `POST /v1/chat/completions` -> `HTTP 200 OK`
- **Verdict Source**: `LLM (Parsed JSON)`
- **Validated Output**:
```json
{
  "repo": "Feel-ix-343/markdown-oxide",
  "issue_number": 541,
  "verdict": "GO",
  "competition_level": "LOW",
  "summary": "Issue #541 is open with zero comments and zero competition signals, indicating low competition. The reported problem is that daily note completions break when the Obsidian daily note format includes folder paths."
}
```
