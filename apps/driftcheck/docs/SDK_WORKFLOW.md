# SDK workflow

DriftCheck uses the OpenMinion 0.1 Python SDK for the part that needs judgement: deciding whether a
mismatch between the docs and the installed code is real drift or a false alarm. Simplified from
`driftcheck/agent.py` (`triage_all`):

```python
from openminion import Agent, subagent, ProviderError, TurnTimeoutError

with Agent(name="driftcheck-investigator", instructions=INVESTIGATOR_INSTRUCTIONS,
           config_path=".openminion/agents.json", agent_id="driftcheck", session_id=scan_id,
           tools=[doc_context, grep_source, read_source, cli_help, python_symbol],  # @tool(min_scope="READ_ONLY")
           forced_tools=["grep_source"]) as investigator:
    judge = subagent(investigator, name="driftcheck-judge", instructions=JUDGE_INSTRUCTIONS,
                     tools=[submit_facts], timeout_seconds=240)
    reporter = subagent(investigator, name="driftcheck-reporter", instructions=REPORTER_INSTRUCTIONS,
                        tools=[submit_issue], timeout_seconds=240)
    for m in mismatches:                       # one thread per finding
        notes = investigator.run(f"{m}\n\nEvidence pack:\n{pack(m)}")
        facts = judge.run(notes.text)          # facts arrive as submit_facts(...) arguments
        verdict = derive_verdict(facts)        # decided in code, not by the model
        if verdict == "confirmed_drift":
            reporter.run(facts_text(facts))    # issue draft arrives as submit_issue(...) arguments
```

Flow:

1. Static pass, no model: every CLI line, Python snippet, inline API reference and link in the docs is
   checked against the installed package. Most claims stop here.
2. Each mismatch gets a deterministic evidence pack (doc context, matching source, `--help` output).
3. The investigator agent reads the code with read-only tools under a budget of three tool calls.
4. The judge subagent records facts with `submit_facts(...)`; OpenMinion checks the arguments against the
   tool schema and DriftCheck validates them again with Pydantic. The verdict is computed from the facts.
5. For confirmed drift the reporter subagent writes a GitHub-issue draft with `submit_issue(...)`.
6. `ProviderError`, `TurnTimeoutError` and `AgentOutputValidationError` are caught per finding, so one
   bad turn never stops a scan. Nothing is posted anywhere automatically.

Why tools instead of `output_type`: on a 7B local model the closure step sometimes rewrote valid JSON
(upstream #720) and the freshness verifier replaced answers with a refusal (#726). Tool arguments are
schema-checked and not rewritten. Details in `BUILDING_BLOCKS.md`.
