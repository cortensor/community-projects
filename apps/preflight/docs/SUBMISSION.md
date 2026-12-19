# Preflight — Cortensor Hackathon #5 submission

- **Hackathon:** Cortensor Hackathon #5 (DoraHacks #2418), OpenMinion 0.1 builder round
- **Deadline:** 2026-12-19 07:59 UTC (16:59 KST)
- **Public repository:** https://github.com/qkrrkdhzdl-arch/preflight-openminion (MIT)
- **Demo video (2:42, 1280x720, recorded run):** https://github.com/qkrrkdhzdl-arch/preflight-openminion/blob/main/docs/demo.mp4
- **Sample report:** https://github.com/qkrrkdhzdl-arch/preflight-openminion/blob/main/examples/sample-report.md
- **Building Blocks Tested:** [`../BUILDING_BLOCKS_TESTED.md`](../BUILDING_BLOCKS_TESTED.md)
- **What We Learned:** [`../WHAT_WE_LEARNED.md`](../WHAT_WE_LEARNED.md)
- **DoraHacks Build:** https://dorahacks.io/build/55447 (submitted 2026-12-19 from `@gaonpark`, status: under review)

## What it does

Preflight reviews a submission repository against the Hackathon #5 checklist and returns a validated `SubmissionReview` (verdict, score, nine criteria with evidence, up to three top fixes), then writes a Markdown report behind an approval callback.

## OpenMinion 0.1 SDK workflow

Turn 1 (analysis):

```python
with Agent(
    config_path=config_path,
    instructions=IDENTITY_LINE,
    tools=[collect_repo_facts, read_repo_file],   # @tool(min_scope="READ_ONLY", idempotent=True)
    forced_tools=["collect_repo_facts"],
    output_type=SubmissionReview,                 # Pydantic v2 model
    session_id=session_id,
) as agent:
    result = agent.run_stream(prompt, timeout_seconds=240, on_delta=on_delta)
```

Turn 2 (approval-gated write):

```python
@tool
def write_report() -> str: ...                    # WRITE_SAFE, not idempotent -> needs approval

with Agent(config_path=config_path, instructions=write_instructions,
           tools=[write_report], forced_tools=["write_report"]) as agent:
    agent.run(write_prompt, approval_callback=approval_callback)
```

## Recorded run

Command:

```bash
python -m preflight examples/sample-submission --out PREFLIGHT_REPORT.md --approve --session preflight-video
```

- Model: `gpt-6-astra` through an OpenAI-compatible relay (`scripts/relay_proxy.py`), `tool_call_strategy: "native"`
- Result: verdict `not_ready`, score 47/100
- Analysis turn: 9 LLM calls, 4 tool calls, 44,821 tokens, 75.5 s, 3 attempts (attempts 1-2 ended with the closure-gate error and were retried on fresh sessions)
- Write turn: `approval requested: write_report (call_WhvvlcEMvBse21RrkjN1XJqf)` -> allowed once -> `PREFLIGHT_REPORT.md` written (2,974 bytes)
- A separate `--deny` run (`preflight-deny1`, run `0963491f020b47a5b4bc7a93de39c366`) confirmed the write is refused: `Confirmation denied. The action was not run.`

## Checklist

- [x] OpenMinion 0.1 Python SDK (`openminion==0.1.27`) as a meaningful part of the runtime
- [x] One useful, repeatable workflow (`python -m preflight <repo> --out PREFLIGHT_REPORT.md`)
- [x] Real model-backed run, no mocked responses (demo video + sample report)
- [x] Public source repository and README with setup and run instructions
- [x] Short explanation of the OpenMinion SDK workflow (README + this file)
- [x] Working example (`examples/sample-submission`) and 1-5 minute demo video (2:42)
- [x] Building Blocks Tested note: what worked and what did not
- [x] What We Learned note with actionable product feedback
- [x] MIT license, STATUS.md, RELEASE.md, PROJECTS.yml, 5 passing unit tests
- [x] Starred and forked openminion/openminion; followed OpenMinion and Cortensor on GitHub

## Disclosure

- Cortensor Portal and Gemma4 were not used (Portal access is optional and was not available in the build environment).
- AI-assisted development was used; the code and the recorded run are in the public repository.
- No secrets are included. The only key-like string is an obviously fake `API_KEY` inside the intentionally broken `examples/sample-submission/main.py`, used to exercise the secret scanner.
