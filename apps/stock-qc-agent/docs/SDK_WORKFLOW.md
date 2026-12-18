# OpenMinion SDK workflow

How this agent is wired on the OpenMinion 0.1 Python SDK
(`openminion==0.1.25`), end to end for one image:

1. **Config** — `config/agents.json` declares agent `stock-qc` on the
   SDK's built-in `openrouter` provider (key from `OPENROUTER_API_KEY`,
   `max_tokens` 4096, temperature 0.2). No secrets live in the repo.
2. **Agent construction** — `stock_qc/agent.py:build_agent()` creates
   `Agent(config_path=..., agent_id="stock-qc", model=<free model>,
   instructions=<six QC rules>, tools=[inspect_image, write_metadata],
   forced_tools=["inspect_image"], session_id="demo-<run>-<image>")`.
   The instructions carry the domain rules; the model override lets the
   runner fall back through free models without editing config.
3. **Forced first tool call** — `forced_tools` makes `inspect_image`
   (a `@tool(min_scope="READ_ONLY", idempotent=True)` OpenCV measurement
   function) run before any model judgement, so verdicts cite numbers,
   not filenames.
4. **Judgement + conditional write** — the model weighs the measurements
   against rules R1–R7 and, only on PASS, calls `write_metadata`
   (Adobe ≤49 keywords, Dreamstime ≤25 single-word keywords, written to
   `out/`). The SDK's action policy pauses writes for confirmation;
   `Agent.run(..., approval_callback=...)` auto-allows this one local,
   reversible write so scripted runs do not stall.
5. **Structured verdict** — instructions require a final ```json block
   (`verdict` PASS/REJECT/REVIEW, `rules`, `reasons`,
   `metadata_written`); `run_demo.py` parses it (and tolerates a
   `<verdict>...</verdict>` variant the model produced once).
6. **Failure handling** — `ProviderError` / turn timeouts are caught per
   model; the runner retries the image on the next free model in
   `QC_MODELS`, pauses 45 s between images for free-tier rate limits,
   and logs every outcome to `demo-log.md` + `out/results.json`.
   Sessions are unique per run and image (reusing a session id across
   runs made the SDK refuse a turn — see BUILDING_BLOCKS_TESTED.md).
