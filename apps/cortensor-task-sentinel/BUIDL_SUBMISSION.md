# DoraHacks BUIDL Submission: Cortensor Task Sentinel

**Hackathon**: [Cortensor Hackathon #5 (DoraHacks ID: 2418)](https://dorahacks.io/hackathon/2418/detail)  
**Track**: Default Track  
**Deadline**: December 18, 2026, 23:59 UTC-8  
**Repository**: https://github.com/manderson240/cortensor-subnet-validator  

This file mirrors what I entered in the DoraHacks form.

---

## Form fields

### Name
```text
Cortensor Task Sentinel
```

### Brief description (98 characters)
```text
OpenMinion agent that checks subnet miner code with a real model. Verdicts come from tool results.
```

### Tags
```text
AI > AI Agents
```

### Team
```text
Mike Anderson
```

### Links
- GitHub: https://github.com/manderson240/cortensor-subnet-validator
- Demo video (177 s, 2560x1440, narrated, shows a live Cortensor Portal `oss-20b` run made during the render): https://raw.githubusercontent.com/manderson240/cortensor-subnet-validator/main/docs/cortensor_live_demo.mp4
- SDK feedback report: https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/cortensor_openminion_feedback_report.md
- Logo (1024x1024 PNG): `docs/cortensor_task_sentinel_logo.png`

### Contact
- Telegram: `manderson240`
- Discord: `miked238725`

---

## Description

# Cortensor Task Sentinel

**Measured.** Across 40 live `gpt-oss:20b-cloud` agent runs after I added the code guard (20 on `openminion` 0.1.20 and 20 on 0.1.24), 0 of 20 exploit runs were certified and 39 of 40 verdicts were correct. The one miss rejected an honest task, so it failed closed. In the 20 runs before the guard, also on 0.1.20, 1 of 10 exploit runs was certified ([`docs/live_reliability.json`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/live_reliability.json), [`docs/live_reliability_0124.json`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/live_reliability_0124.json), [`docs/live_reliability_before_verdict_fix.json`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/live_reliability_before_verdict_fix.json)).

**Worst case** across those 40 runs: one honest task rejected because the model called no tool, and a slowest single turn of 82.1 s, both in the 0.1.20 batch. The worst on 0.1.24 was no miss and a slowest turn of 46.1 s.

**Reproduce the numbers:** `uv run python scripts/tally_live_runs.py` re-derives every figure above from the three committed batch files, with no model, no key and no network.

**Trade-off:** I chose fail closed. A turn where the model never checked the submitted program is rejected, not certified. After the guard that cost 1 of 20 honest runs, a turn in which the model called no tool at all. The baseline batch before the guard had the same kind of miss. The gain was 0 of 20 certified exploits.

**Integrity checklist:** `uv.lock` pins `openminion` 0.1.24, `uv run pytest -q` gives 79 passed, `uv run python scripts/ablate_receipt_checks.py` exits 0 only if every receipt check is caught by a test, and the live Portal receipt is [`outputs/cortensor_portal_run_receipt.json`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/outputs/cortensor_portal_run_receipt.json).

**Read this first.**
- `uv run sentinel` is the offline demo. It runs locally with no model and no key.
- The demo video shows a live run on Cortensor Portal (`oss-20b`) made while the video was rendered on 2026-12-11. The Portal lines on screen are the lines that run printed.
- The live path needs `CORTENSOR_API_KEY`: `uv run sentinel --live --provider portal`.
- `--provider replay` runs the agent loop against a scripted local server. It is not a model.

### Why I built this
In Cortensor subnets, miners submit code and task outputs that validators have to check before recording results. Sending raw miner code straight to an LLM is slow, costs tokens on submissions that are obviously broken, and exposes the validator node to unsafe calls (`eval`, `exec`, `os.system`, `subprocess`, sockets) or infinite loops.

### How it works
I built Cortensor Task Sentinel with the OpenMinion 0.1 Python SDK (`openminion` v0.1.24, MIT License). `uv run sentinel --live --provider portal` gives each submission to an `openminion.Agent` backed by live Cortensor Portal (`https://api.cortensor.app/v1`, default `oss-20b`, and any OpenAI-compatible endpoint works by URL). The model decides which tools to call:

1. `audit_code_safety`: walks the Python AST in under 0.2 ms and blocks forbidden modules (`os`, `sys`, `subprocess`, `socket`), dangerous builtins (`eval`, `exec`, `open`, `__import__`, `getattr`), and dunder sandbox escapes (`__class__`, `__subclasses__`, `__globals__`).
2. `execute_test_case`: runs code that passed the audit against a test input in a child process with a restricted builtins namespace, a hard wall clock kill, and memory and CPU limits.
3. `create_attestation_receipt`: signs the outcome with an epoch-fenced HMAC-SHA256 signature. That single task receipt is for the demos only (shared secret). The batch receipts described below use ed25519 per-validator keys.

The verdict is computed from the tool results on the submitted code, not from the model's reply. In my test runs the model rewrote the malicious submission (removing `import os`) before testing it in 5 of 10 runs on 0.1.20 and passed a changed program in 3 of 10 runs on 0.1.24, and once it certified the rewrite before I added this check.

The demo video (177 s) shows a live run of `uv run sentinel --live --provider portal` against Cortensor Portal (`https://api.cortensor.app/v1`, model `oss-20b`) made while I rendered the video on 2026-12-11, saved in `docs/live_run_capture.jsonl`. In that run `task-fibonacci-10` was certified in 5 LLM calls and 419.4 s, and `task-exploit-attempt` was rejected in 4 LLM calls and 434.8 s on its third attempt, after two Portal provider errors. The test suite, the offline sentinel demo, `sentinel keygen`, `batch`, `verify` and `quorum` were also run fresh during that render, so it shows 75 passed and a receipt from an untrusted key being refused.

### Visual Architecture & Live Terminal Proof
![Cortensor Task Sentinel Architecture](https://raw.githubusercontent.com/manderson240/cortensor-subnet-validator/main/docs/architecture_diagram.png)

![Live Cortensor Portal Verification Run](https://raw.githubusercontent.com/manderson240/cortensor-subnet-validator/main/docs/portal_live_screenshot.png)

### Building Blocks Tested
- `Agent` + `agent.run()` with a config file pointing the OpenAI-compatible provider at a local Ollama server and live Cortensor Portal (`https://api.cortensor.app/v1`).
- `@tool` schemas from type hints, and `@tool(min_scope="READ_ONLY", idempotent=True)`.
- `forced_tools`, sessions, `AgentRunResult.stats` / `metadata`, and `OPENMINION_LLM_DEBUG`.
- `@tool(dangerous=True)` with `agent.run(approval_callback=...)`, added 2026-12-11 after the Portal runs and the video: the receipt tool asks a signing gate that recomputes the verdict from the tool results and approves only a matching receipt, so a model that rewrote the program is refused at the signing step. Shown in the scripted replay run, not yet on Portal.

### What We Learned (details and raw data in the report)
- An agent profile with only `provider` fails every turn: the empty `default_channel` is denied by the inbound authenticity check even in `warn` mode. Setting `default_channel: console` fixes it.
- A session id stays bound to its first channel, so a failed first turn poisons the session id.
- Bare `@tool` blocks non-interactive runs: `agent.run()` returns the approval prompt as the answer.
- A `dangerous=True` tool with no `approval_callback` is skipped with no exception: `agent.run()` returns "Policy confirmation required." and `tool_errors: 0` (report 3M, pinned by a test).
- A tool returning a dataclass fails the turn with "not JSON serializable", and stats then report `tool_calls: 0, tool_errors: 0`.
- `forced_tools` did not guarantee the call (across the two 0.1.20 batches, `docs/live_reliability.json` and `docs/live_reliability_before_verdict_fix.json`, 2 of 20 forced turns ran no tool, and in the 0.1.24 batch `docs/live_reliability_0124.json` 1 of 10 forced turns ran no tool and failed closed. The honest task had 1 of 10 no-tool turns in each 0.1.20 batch and 0 of 10 on 0.1.24).
- One three-tool verification costs typically 8 to 10 LLM calls on defaults (range 4 to 14, median 9 over 20 tasks on 0.1.24 in `docs/live_reliability_0124.json`, 16 of 20 in 8 to 10). On 0.1.20 the per-purpose counts showed 2 of them were freshness-classifier calls that these tasks do not need.
- The default 90 s turn timeout is short for local or decentralized models, and runtime state (6.6 MB) is written to `./.openminion`.
- On live Cortensor Portal (`https://api.cortensor.app/v1`), default OpenMinion pre-turn `auto_fact_extraction` (226.7 s), `entry`, and `freshness_classify` spent 414.0 s on `gemma4` before any tool ran and hit 600 s timeouts, while OpenMinion also disables HTTP retries for Cortensor (`cortensor_portal_no_idempotency`). Disabling `memory_enabled`, `auto_fact_extraction`, and `reflection` in `write_agent_config("portal", ...)` (leaving `thinking` at default, because `thinking: "off"` caused `gemma4` to hit `invalid_task_context_update`), setting a 900 s timeout, and wrapping each task in bounded retries let `oss-20b` complete both verification tasks live end-to-end on Cortensor Portal.
- Suggestions: caller-bound tool arguments, a working minimal config, loud failures in non-interactive runs, a first-class low-overhead flag for slow decentralized routers, clean SQLite handle closing on cancelled turns, and a headless `openminion-core`.

Full report: [docs/cortensor_openminion_feedback_report.md](https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/cortensor_openminion_feedback_report.md)

### Upstream OpenMinion and Cortensor contributions
- Cortensor Community Projects PR: [cortensor/community-projects#104](https://github.com/cortensor/community-projects/pull/104) (`apps/cortensor-task-sentinel`, MIT License, `openminion==0.1.24`).
- Bug report: [openminion/openminion#733](https://github.com/openminion/openminion/issues/733), a circular import between `openminion.modules.tool.executor` and `modules.tool.registry` (still present in PyPI 0.1.24).
- Fix PR: [openminion/openminion#734](https://github.com/openminion/openminion/pull/734), which defers the `ToolSpec` import in `executor.py` and adds an isolated-import regression test. The maintainer reopened it and called the bug "a general Python API defect" ([comment](https://github.com/openminion/openminion/pull/734#issuecomment-6821619048)), and later reviews kept the source fix accepted. Four of the eight reviews requested changes (three within the first ten hours, and one on 2026-11-24 about a rewrite that shortened variable names), and I made each change. The [latest review](https://github.com/openminion/openminion/pull/734#pullrequestreview-6273848014) on 2026-12-10 accepts the diff and the rebase, and all hosted checks on that head passed when I looked on 2026-12-10. The maintainer is still holding changes to the tool and execution core, and green checks do not lift that hold. It is not merged yet. I keep the branch rebased as `dev` moves, so the current head and checks are on the PR itself.
- Follow-up issues with minimal repros: [openminion/openminion#887](https://github.com/openminion/openminion/issues/887), [#888](https://github.com/openminion/openminion/issues/888) and [#889](https://github.com/openminion/openminion/issues/889).

### Verification
- 79 tests pass in under two minutes on `openminion==0.1.24` with no network or model (`tests/test_validator.py` and `tests/test_verify_page.py`), including a bare `except` loop and a memory bomb that must fail without hanging, four sandbox escape probes (frame walk, format string, `globals()`, `__mro__`), a regression test for the model-rewrite case, one proving a reachable Portal cannot certify wrong code, Portal lean config validation, and bounded Portal retry behavior, and the scripted replay run (`uv run sentinel --live --provider replay`, a scripted local server and not a real model) through `agent.run` for the honest, exploit and rewrite cases, plus ed25519 batch receipts, verification that refuses tampered, wrongly signed and untrusted receipts, and validator quorum (`sentinel keygen`, `batch`, `verify`, `quorum`).
- Ablation of the receipt checks ([`scripts/ablate_receipt_checks.py`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/scripts/ablate_receipt_checks.py), results in [`docs/receipt_ablation.json`](https://github.com/manderson240/cortensor-subnet-validator/blob/main/docs/receipt_ablation.json)): I switched off each of the 9 checks one at a time, and every one made at least one test fail. Without the trusted key list, a receipt signed with the attacker's own key verifies. Without the signature check, an edited receipt verifies.
- Browser receipt check with no server and no key: open https://manderson240.github.io/cortensor-subnet-validator/verify.html or `docs/verify.html` from a clone. It counts the quorum with the same rules as `sentinel quorum`, and its Forge a receipt button shows one changed character dropping a vote. Node tests compare it with the Python code on named cases and on 500 random receipts, byte for byte, and eight planted bugs in it are each caught.
- Live Cortensor Portal receipt and demo video on `openminion==0.1.24`: [outputs/cortensor_portal_run_receipt.json](https://github.com/manderson240/cortensor-subnet-validator/blob/main/outputs/cortensor_portal_run_receipt.json) and [docs/cortensor_live_demo.mp4](https://raw.githubusercontent.com/manderson240/cortensor-subnet-validator/main/docs/cortensor_live_demo.mp4) (`oss-20b` at `https://api.cortensor.app/v1`. The receipt, from 2026-11-24: `task-fibonacci-10` certified in 6 LLM calls / 722.6 s, `task-exploit-attempt` rejected in 5 LLM calls / 651.6 s on first attempt. The video run, from 2026-12-11: 5 LLM calls / 419.4 s and 4 LLM calls / 434.8 s.)
- Live local receipt on `openminion==0.1.24`: [outputs/live_model_run_receipt.json](https://github.com/manderson240/cortensor-subnet-validator/blob/main/outputs/live_model_run_receipt.json) (`gpt-oss:20b-cloud`: honest task certified in 10 LLM calls / 24.7 s, `os.system` exploit blocked in 9 LLM calls / 34.9 s).
- 20 recorded live agent turns on the shipped `openminion==0.1.24` (2026-12-05): correct verdict on 20, the exploit never certified (`docs/live_reliability_0124.json`, rerun with `scripts/reliability_batch.py`). The earlier 0.1.20 batch had 19 of 20, the miss a skipped workflow that failed closed (`docs/live_reliability.json`).

### Limits
- The model does not always finish the workflow. It sometimes replies without calling a tool, and those runs fail closed with no certification.
- A live Portal task takes 5 to 6 LLM calls and over 10 minutes per task on `oss-20b`.
- The safety check is a static denylist plus a child process with a wall clock kill and memory and CPU limits, not a full sandbox. The child shares the host filesystem and network, so a production validator should add a container.
- The resource limits need Unix.
- Batch receipts are ed25519 signed, and `verify` and `quorum` accept only keys in a trusted keys file the verifier chooses. Trust is a hand kept file of public keys, with no registry, rotation or revocation. The epoch is signed but not checked, so a valid receipt from an old epoch still counts. The single task demo receipt is still HMAC with a shared key. See "Fit with Cortensor validation" in the README (https://github.com/manderson240/cortensor-subnet-validator#fit-with-cortensor-validation).

The full list is in the README under Limits.

### Future roadmap
- Get upstream contributions reviewed and merged (`openminion/openminion#734` circular import fix and `cortensor/community-projects#104` app submission).
- Add caller-bound argument validation helpers in OpenMinion policies so validators can pin submitted code hashes before execution.
- Expand deterministic sandbox rules and add a key registry with rotation and revocation for the trusted validator keys.

```bash
git clone https://github.com/manderson240/cortensor-subnet-validator.git
cd cortensor-subnet-validator
uv run pytest
uv run sentinel --live --provider portal          # live Cortensor Portal with CORTENSOR_API_KEY
SENTINEL_MODEL=gpt-oss:20b-cloud uv run sentinel --live   # any local OpenAI-compatible server
```

---

## Architecture diagrams

The diagram is `docs/architecture_diagram.png`, shown at the top of the README.
