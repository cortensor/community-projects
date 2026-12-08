# Draft issue for openminion/openminion (not filed yet)

**Title:** brain: closure judge copies an id from the user turn into `memory_use_refs`, the validator raises, and the turn ends "closure judgment unavailable"

**Version / environment:** `openminion==0.1.25`, Python 3.12.13, macOS 26.2, provider OpenRouter `openai/gpt-4.1-mini`, `Agent(tools=[...])` (read-only tools), memory enabled (default config from `openminion setup --provider openrouter`).

**Steps**

1. `Agent(tools=[get_entry, read_lines], instructions=...)` where `get_entry(entry_id: str)` returns a text record.
2. `agent.run("Classify changelog entry C1 for this project.")`
3. The act loop calls `get_entry("C1")` and `read_lines(...)` and writes a correct final answer.
4. The closure judge returns `satisfied=true, next_action="close"` with
   `memory_use_refs=[{"record_id": "C1", "producer_kind": "model", "producer_id": "<random>"}]`
   while `state.decision_memory_refs` is empty.
5. `_validate_closure_memory_use_refs` raises `ValueError("judge memory use references unavailable memory")`;
   `_evaluate_closure_or_unverified` swallows it as `closure_judge_exception`; the run returns
   `"[act] closure judgment unavailable; turn marked unverified and stopped."`

Instrumented with a wrapper around `modules/brain/execution/runtime/closure/evaluator.py::_validate_closure_memory_use_refs` (script: `probes/` in https://github.com/rimurut12x-droid/pinbump).

**Expected:** with no decision memory available, the judge is not offered `memory_use_refs`, or unknown refs are dropped (and logged) instead of failing a turn whose answer was already correct.

**Actual:** a correct answer is discarded. In our runs, the turn failed on every retry while the id in the user turn looked like a record id (`C1`). Using a plain number ("entry number 1") stopped the hallucinated ref.

**Impact:** any tool-using agent whose prompt contains short ids (ticket ids, entry ids) can lose valid answers. The exception text never reaches the caller (see #1021), so it took a monkeypatch to find.

**Related:** #905 (fail closed when the judge raises), #1021 (unavailable returned as text), #720 (judge replaces output_type answers).
