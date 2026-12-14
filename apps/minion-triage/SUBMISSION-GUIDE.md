# MinionTriage — Cortensor Hackathon #5 Submission Guide

- **Hackathon:** Cortensor Hackathon #5 (`https://dorahacks.io/hackathon/2418/detail`)
- **Deadline:** **December 19, 2026 at 08:59 CET** (December 18, 2026 Pacific Time)
- **Prize Pool:** \$1,150 across 5 winners (\$500 / \$300 / \$200 / \$100 / \$50 in \$COR) + bonus consideration for upstream OpenMinion bug reports with substantive fix PRs.

---

## Step 1: Get a Free API Key for Your Real Model-Backed Video Demo

Hackathon #5 rules require a **1–5 minute demo video showing a real model-backed run** (not echo/demo mode). Choose whichever backend is easiest for you:

### Option A — Google Gemini (Free Tier, Fastest Setup)
1. Visit <https://aistudio.google.com/apikey> and sign in with a Google account.
2. Click **Create API key** and copy it.
3. Copy `.env.example` to `.env` inside `./cortensor-minion/` and add:
   ```dotenv
   GEMINI_API_KEY=your_gemini_key_here
   ```
4. Verify with:
   ```powershell
   .\.venv\Scripts\minion-triage.exe doctor
   .\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider gemini --approve-write
   ```

### Option B — OpenRouter (Free Models Available)
1. Visit <https://openrouter.ai/settings/keys>, create a free account, and generate a key.
2. Put `OPENROUTER_API_KEY=sk-or-...` in `.env`.
3. Run:
   ```powershell
   .\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider openrouter --model meta-llama/llama-3.3-70b-instruct:free --approve-write
   ```

### Option C — Cortensor Portal (Encouraged Hosted Path for Hackathon #5)
1. If you receive Cortensor Portal access through the Hackathon #5 team / Discord, set `CORTENSOR_API_KEY=...` in `.env`.
2. Run:
   ```powershell
   .\.venv\Scripts\minion-triage.exe run fixtures\issues\issue_proration_zero_days.json --repo fixtures\sample-repo --provider cortensor-portal --model oss-20b --approve-write
   ```

> **Security check:** `.env` is ignored by `.gitignore`. Never show your API key on screen in OBS or commit `.env` to git.

---

## Step 2: 2-Minute OBS Terminal Demo Voiceover Script

**OBS Setup:** Record a single 1920x1080 Windows Terminal window at 14–16pt font. Make sure `.env` has your chosen API key so `RUN-DEMO.bat` automatically runs against the live hosted model (`--provider auto`).

- **[0:00 – 0:20] Hook & Workflow Overview**
  > *"Hi everyone — this is MinionTriage, a repeatable GitHub Issue Triage, File Verification, and Minimal Test-Stub Agent built on the OpenMinion 0.1.24 Python SDK for Cortensor Hackathon #5. Instead of a toy chat wrapper, MinionTriage runs a four-stage engineering pipeline through OpenMinion's real runtime: read-only repository verification, structured Pydantic classification, a bounded reproduction subagent, and a policy-gated peer handoff that writes a minimal pytest or vitest stub."*

- **[0:20 – 0:45] Live Doctor & Dry-Run Policy Gate (`RUN-DEMO.bat` Steps 1–3)**
  > *(Launch `RUN-DEMO.bat`.)*
  > *"First, `minion-triage doctor` confirms OpenMinion 0.1.24 is installed and detects our live provider credentials — supporting Cortensor Portal, Cortensor Router, Gemini, OpenRouter, OpenAI, and Ollama with zero code changes.*
  > *Now watch Stage 1: the primary `Agent` calls `run_stream()` with three `@tool(min_scope='READ_ONLY', idempotent=True)` tools. Because they are declared read-only, OpenMinion's ActionPolicy lets them run automatically. It verifies `src/billing/proration.py` and catches that `src/billing/legacy_tax.py` is stale or missing, returning a validated Pydantic `TriageClassification`.*
  > *In Stage 2, a bounded `subagent()` with isolated context and an explicit timeout inspects the code excerpt and returns a typed `ReproPlan` with a minimal `pytest` stub.*
  > *Now look at Stage 3 in dry-run mode: `transfer_to_stub_writer` and `write_test_stub` are `WRITE_SAFE`, so OpenMinion's ActionPolicy pauses and consults our `approval_callback`. Because `--approve-write` was not passed, the callback denies it and zero files are written to disk."*

- **[0:45 – 1:25] Approved Run (`--approve-write`) + `submit_turn()` Streaming (Step 4)**
  > *(Step 4 executes with `--approve-write`.)*
  > *"Now we run the exact same issue with `--approve-write`. Our `approval_callback` returns `allow_once` for the handoff and for `write_test_stub`. The stub is persisted to `output/demo-approved/tests/test_repro_issue_418_proration.py`. Finally, Stage 4 uses `APIRuntime.submit_turn()` to stream typed `TurnChunk` events on the shared SQLite session and produce the executive brief alongside full JSON execution telemetry."*

- **[1:25 – 1:50] Tests & Upstream OpenMinion 0.1.24 SDK Findings**
  > *(Run `.\.venv\Scripts\pytest.exe -v` in the terminal.)*
  > *"All 19 pytest tests pass — including full end-to-end runs through OpenMinion's real HTTP/tool/policy stack AND four minimal repro tests in `test_upstream_sdk_findings.py` proving real bugs we uncovered in OpenMinion 0.1.24: `subagent()` dropping `parent.agent_id`, `_extract_json_object()` failing when prose quotes an earlier JSON snippet, `execute_tool_spec_call()` stripping explicit `None` arguments via `exclude_none=True`, and `Handoff` not forwarding turn cancellation or approval callbacks. Each finding has a unified patch diff in `UPSTREAM-SDK-FINDINGS.md`."*

- **[1:50 – 2:00] Closing**
  > *"Everything is one-command reproducible from the README. Thanks to the Cortensor and OpenMinion teams!"*

---

## Step 3: Publish Repo, Open Upstream Fix PRs (Bonus), and Submit Before Dec 19, 08:59 CET

### 3.1 Push MinionTriage to Your Public GitHub Repository
```powershell
cd cortensor-minion
git status
# Verify .env and .venv are NOT tracked:
git ls-files | Select-String "\.env$|\.venv"
# Create a public GitHub repo (e.g. https://github.com/<your-username>/cortensor-minion), then:
git remote add origin https://github.com/<your-username>/cortensor-minion.git
git branch -M main
git push -u origin main
```

### 3.2 Bonus Points: Report & Submit Upstream Fix PRs to `OpenMinion/openminion`
Per Hackathon #5 rules (*"Report an original, reproducible bug... Wait for the team to acknowledge... Make a substantive fix attempt and submit as a PR"*):
1. Star & fork <https://github.com/openminion/openminion>.
2. Open GitHub issues at <https://github.com/openminion/openminion/issues/new> using the exact reports and minimal repros in [`UPSTREAM-SDK-FINDINGS.md`](UPSTREAM-SDK-FINDINGS.md) (especially **Finding #1: `subagent()` drops `parent.agent_id`** and **Finding #2: `Agent._coerce_output()` fails when earlier prose includes `{...}`** — both are high-impact and clean 10-line fixes!).
3. Once maintainers acknowledge scope, apply the unified patch diffs from `UPSTREAM-SDK-FINDINGS.md` on a branch in your fork, add unit tests to `tests/api/test_handoff.py` / `tests/api/test_agent.py`, and open the PRs! Link both issue + PR URLs in your hackathon submission.

### 3.3 Submit Hackathon #5 PR + DoraHacks BUIDL
1. **Check the dedicated Hackathon #5 submission repository URL** on <https://dorahacks.io/hackathon/2418/detail>, <https://x.com/cortensor>, and <https://github.com/cortensor> before submitting.
   - *Note:* As of November 25, 2026, the DoraHacks detail page states *"The repository URL will be added before kickoff"* and the existing Cortensor community hub is `https://github.com/cortensor/community-projects` (`apps/` directory).
   - Once the dedicated Hackathon #5 PR repository is confirmed (or if submitting via `cortensor/community-projects`):
     1. Fork the target submission repo.
     2. Create a branch (e.g. `dev-<your-github-handle>-minion-triage`).
     3. Add your project folder (or submission entry linking your public `cortensor-minion` repo, demo video URL, `README.md`, `STATUS.md`, `RELEASE.md`, `UPSTREAM-SDK-FINDINGS.md`).
     4. Open a Pull Request including:
        - Public repo URL & 1–5 min demo video link (YouTube unlisted/public or Loom)
        - Short OpenMinion 0.1 SDK workflow summary
        - **Building Blocks Tested** section (copied from `README.md`)
        - **What We Learned** section (copied from `README.md`)
        - Links to any upstream `openminion/openminion` bug issues + fix PRs
2. **Submit on DoraHacks** (<https://dorahacks.io/hackathon/2418/detail>) before **December 19, 2026, 08:59 CET**, attaching your public repo link, demo video link, and PR link!
