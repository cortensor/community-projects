# Final run — Research Brief Agent (19 Dec 2026)

## Result

Finished, sourced brief produced end-to-end by the agent itself.
Backend: **local Ollama on a VM — not Cortensor Network.** Rp0, no API key.

- Topic: Venus (fresh session, new output file)
- Model: `qwen3:1.7b` (Ollama 0.40.18, Q4_K_M, CPU), think=false via
  OpenMinion "minimal" reasoning profile, `tool_call_strategy="native"`
- Tool calls: 2 (`wikipedia_search` → `wikipedia_fetch`), 0 tool errors
- LLM calls: 8; input tokens 22,468; output tokens 1,394
- Wall time: 691 s (agent duration_ms 680,852)
- Session: `research-brief-venus-1797613177`
- Run id: `bcd3ef426c0042f0a9c1e6bda8cf7c0d`
- Validation: **PASSED** (output contract: summary, ≥2 key points,
  source URL observed in tool telemetry, next steps present)
- Brief: `outputs/venus-brief.md`
  (sha256 `8f8b663186086360909bfa73d3d96892cf07e1663207b3740a8882e7294ac91d`)
  citing https://en.wikipedia.org/wiki/Venus
- Run log (real terminal output): `demo/venus-run.log`
- Demo video: `demo/cortensor-demo-final.mp4` — 96.2 s, 1280x720, H.264,
  1,591,795 bytes, sha256
  `41ccb4daa1ecb73526543cfde2732a6a62d2f307b2d101d3f615c97c1470169d`.
  Real terminal capture of the run above; waiting time trimmed, labelled
  on screen. Rendered by `demo/support/render_terminal_video.py` from the
  recorded log — no re-typed or invented output.

## What changed to get here

1. Output-contract validator (`brief_agent/brief.py`): rejects empty,
   refusal/fallback, unsourced, unobserved-source, and takeaway-less
   briefs; CLI exit code 2, no brief file written.
2. Prose answers rendered into brief structure from the agent's own
   sentences + tool source telemetry — brief content is never written
   or patched by the app.
3. Tools record observed sources and return source title/URL in results;
   `wikipedia_fetch` strips the "(https://…)" suffix models copy from
   search lines (first final attempt failed validation on missing
   next_steps only; fixed contract, re-ran once, passed).
4. Fresh session per run; think=false forwarded for Ollama.
5. 16 regression tests pass (`tests/test_brief.py`).

Local commits: `015cf13` (validator + telemetry), `c416058` (fetch title
+ inline next_steps fixes).

## Submission links

- DoraHacks entry: https://dorahacks.io/build/51999
- PR: https://github.com/cortensor/community-projects/pull/262
  (fork `anzdex/community-projects`, branch
  `hackathon-5-research-brief-agent`, app `apps/research-brief-agent/`)
- Source repo: https://github.com/anzdex/cortensor-research-brief-agent
