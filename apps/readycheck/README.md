## ReadyCheck — is your hackathon project ready to submit?

ReadyCheck is an OpenMinion 0.1 agent that reviews a project folder before a deadline: README with run instructions, license, tests, demo link, committed `.env` files and secret-looking strings. Deterministic read-only tools compute the facts and a 10-point score. The agent picks the verdict and the top fixes, saves a Markdown report only after a human approves it, and answers a follow-up question.

Runs on a **real local model**: Qwen2.5-3B-Instruct Q4_K_M via llama-cpp-python on 4 CPU cores. No hosted API key, no GPU.

- **Repo (Apache-2.0):** https://github.com/mikshuliak-ui/readycheck
- **Demo video (90 s):** https://github.com/mikshuliak-ui/readycheck/blob/main/video/readycheck-demo.mp4
- **Real-model results and logs:** https://github.com/mikshuliak-ui/readycheck/tree/main/runs/real-model

### Quick start
```sh
pip install -e ".[dev,local-model,sentry]"
./scripts/serve_local_model.sh        # Qwen2.5-3B GGUF on :8080
./scripts/setup_openminion.sh         # OpenMinion -> ReadyCheck's LLM tap on :8081
./scripts/run_demo.sh                 # review the deliberately broken sample, save (approval), follow-up
pytest -q                             # no model needed
```

### OpenMinion SDK workflow
`Agent(instructions, output_type=Verdict, tools=[4 read-only @tool])` → `Agent.run` → read-only tools (`readiness_score`, `secret_scan`, `readme_report`, `read_file`) → typed `Verdict` (pydantic). Save turn: a separate agent with the write tool `save_report`, gated by OpenMinion's action policy and `approval_callback`. Follow-up: a fresh session with the review result passed in. A small local reverse proxy ("LLM tap") labels every model request with the runtime stage that sent it.

### Building blocks tested
Agent execution, models (custom OpenAI-compatible connection), tools (`READ_ONLY` scope vs default write scope), permissions (action policy + `approval_callback`), sessions (`session_id`, `resume=True`), memory (on vs `memory_enabled: false`), typed output, diagnostics (`AgentRunResult.stats`). Details: [BUILDING_BLOCKS.md](https://github.com/mikshuliak-ui/readycheck/blob/main/BUILDING_BLOCKS.md)

### Findings (what broke, with evidence in runs/real-model/)
1. **Resumed sessions block tool calls on small models.** With `resume=True` the session has an active task, so OpenMinion requires a `task_update` field on the next tool call. Qwen2.5-3B never sends it, so the save turn ended with "could not safely update the task conditions" before `approval_callback` ran. Reproduced in every run. Workaround: fresh sessions.
2. **Runtime-internal calls dominate cost on local models.** One review turn: 18–26 model calls; in the run after fix 1, 12 of 22 calls and 31K of 78K input tokens were memory extraction, freshness classifier, loop guard and closure judge, none of which is visible in `AgentRunResult`.
3. **Freshness fallback.** A required `freshness` object is injected into every tool schema; when the model omits it, a separate classifier call (with retry) runs.
4. **Internal schemas crash llama-cpp-python's grammar builder** (`maxLength`, `maxItems`, `pattern`); the tap strips them.
5. **60 s default provider timeout + retry** queues duplicate requests on slow CPU models; raised to 1200 s.
6. **Policy outcomes come back as reply text**, not as a `run_state` or exception (pending approval, unverified closure).

### What we learned
Keep facts in tools and judgment in the model; make policy outcomes machine-readable; offer a "lean turn" profile for local read-only agents; expose a per-stage call budget in `stats`. Full notes: [WHAT_WE_LEARNED.md](https://github.com/mikshuliak-ui/readycheck/blob/main/WHAT_WE_LEARNED.md)
