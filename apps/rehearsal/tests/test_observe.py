import json

from rehearsal.observe import SELECTOR_MARKER, coverage, observe
from rehearsal.skillfile import load_skill


def _call(system: str, user: str, reply: dict) -> dict:
    return {"status": 200, "request": {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            "response": {"choices": [{"message": reply}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}}


CATALOG = "Available skills: - id=plan-checkpoints | name=Plan - id=meeting-notes | name=Notes\nUser message: \"x\"\n"


def test_reads_pick_from_plain_json(plan_checkpoints) -> None:
    doc = load_skill(plan_checkpoints)
    obs = observe([_call(SELECTOR_MARKER, CATALOG, {"content": '{"skill_ids": ["plan-checkpoints"]}'})], doc, "plan-checkpoints")
    assert obs.selector_ran and obs.picked("plan-checkpoints")
    assert obs.catalog_ids == ["plan-checkpoints", "meeting-notes"]


def test_reads_pick_from_native_tool_call(plan_checkpoints) -> None:
    doc = load_skill(plan_checkpoints)
    reply = {"content": None, "tool_calls": [{"type": "function", "function": {
        "name": "submit_output", "arguments": json.dumps({"skill_ids": ["meeting-notes"], "intent": "notes"})}}]}
    obs = observe([_call(SELECTOR_MARKER, CATALOG, reply)], doc, "plan-checkpoints")
    assert obs.picked_ids == ["meeting-notes"] and not obs.picked("plan-checkpoints")


def test_reads_pick_from_tool_calls_wrapper(plan_checkpoints) -> None:
    doc = load_skill(plan_checkpoints)
    content = 'Sure: {"tool_calls":[{"name":"submit_output","arguments":{"skill_ids":[]}}]}'
    obs = observe([_call(SELECTOR_MARKER, CATALOG, {"content": content})], doc, "plan-checkpoints")
    assert obs.picked_ids == [] and obs.selector_ran


def test_measures_a_cut_off_recipe(plan_checkpoints) -> None:
    doc = load_skill(plan_checkpoints)
    snippet = ("[SKILL SNIPPET]\nSkill: Plan with Checkpoints\n\nSkill ID: plan-checkpoints\n\nProcedure:\n"
               "## Step 1 - Restate the goal\nWrite a one-sentence goal statement in user language.\n\n[truncated]\n"
               "[CONSTRAINTS & POLICY]\nRespond directly.")
    obs = observe([_call("sys", snippet, {"content": "ok"})], doc, "plan-checkpoints")
    assert obs.snippet_seen and obs.snippet_truncated
    assert len(obs.delivered) == 1 and obs.delivery_ratio == 1 / 8
    assert any("Ends with Next action" in m for m in obs.missing)
    assert obs.prompt_tokens == 100 and not obs.tokens_estimated


def test_coverage_counts_whole_and_partial() -> None:
    units = [("step", "Collect only the evidence profiles needed to explain current impact."), ("check", "Ends with Next action.")]
    delivered, partial, missing = coverage(units, "1. Collect only the evidence profiles needed to explain cur...")
    assert partial and not delivered and missing == ["check: Ends with Next action."]


def test_records_what_the_picker_sees(plan_checkpoints) -> None:
    from rehearsal.observe import picker_sees

    doc = load_skill(plan_checkpoints)
    catalog = ("Available skills:\n- id=plan-checkpoints | name=Plan with Checkpoints | summary=- **Goal:** Produce a plan.\n"
               "- id=meeting-notes | name=Notes\nMaximum skills to select: 4\nUser message: \"x\"\n")
    obs = observe([_call(SELECTOR_MARKER, catalog, {"content": '{"skill_ids": []}'})], doc, "plan-checkpoints")
    assert obs.picker_view.startswith("id=plan-checkpoints | name=Plan with Checkpoints")
    assert "meeting-notes" not in obs.picker_view
    assert picker_sees(doc, obs.picker_view) == {"description": False, "when_to_use": False}


def _answer_turn(reply: dict) -> dict:
    return {"status": 200,
            "request": {"messages": [{"role": "user", "content": "plan it"}],
                        "tools": [{"type": "function", "function": {"name": "respond"}}]},
            "response": {"choices": [{"message": reply}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}}


def test_reads_the_models_own_answer(plan_checkpoints) -> None:
    skill = load_skill(plan_checkpoints)
    native = {"tool_calls": [{"type": "function", "function": {"name": "respond", "arguments": json.dumps(
        {"answer": "Stage 1: design.", "task_update": {"operation": "start", "expected_revision": 0, "user_quote": "plan it"}})}}]}
    obs = observe([_answer_turn(native)], skill, "plan-checkpoints")
    assert obs.model_answer == "Stage 1: design."
    assert obs.model_note == "the model's task_update (start) had no objective"

    # Some models write the call as JSON in the text; OpenMinion accepts that too. The last answer turn decides.
    written = {"content": json.dumps({"tool_calls": [{"name": "respond", "arguments": {
        "answer": "Plan:", "task_update": {"operation": "start", "objective": "Plan it", "expected_revision": 0,
                                           "user_quote": "plan it"}}}]}, indent=2)}
    obs = observe([_answer_turn(native), _answer_turn(written)], skill, "plan-checkpoints")
    assert obs.model_answer == "Plan:" and obs.model_note is None

    # A reply that asks a question instead of answering leaves nothing to compare.
    clarify = {"tool_calls": [{"type": "function", "function": {"name": "clarify", "arguments": "{}"}}]}
    assert observe([_answer_turn(native), _answer_turn(clarify)], skill, "plan-checkpoints").model_answer is None


def test_a_neighbours_snippet_is_not_the_skills() -> None:
    from rehearsal.observe import is_skill_block

    assert is_skill_block("Skill: Plan\n\nSkill ID: plan-checkpoints\n", "plan-checkpoints")
    assert not is_skill_block("Skill: Release\n\nSkill ID: release-notes\n", "notes")
    assert not is_skill_block("id: release-notes and more", "notes")
    assert is_skill_block("about the notes skill", "notes")


def test_the_skill_block_ends_with_its_message(plan_checkpoints) -> None:
    """OpenMinion puts the skill block at the end of the system message; the user's request follows in its own
    message. Words in the request must not count as part of the skill the model received."""
    doc = load_skill(plan_checkpoints)
    system = ("You are an agent.\n[SKILL SNIPPET]\nSkill: Plan with Checkpoints\n\nSkill ID: plan-checkpoints\n\n"
              "Procedure:\n## Step 1 - Restate the goal\nWrite a one-sentence goal statement in user language.\n\n"
              "[truncated]")
    request = "Make a plan that contains 2-5 checkpoints, where every task has Action and Verify; end with Next action."
    obs = observe([_call(system, request, {"content": "ok"})], doc, "plan-checkpoints")
    assert obs.snippet_text.endswith("[truncated]")
    assert not any(u.startswith("check:") for u in obs.delivered + obs.in_other_words)
    assert obs.snippet_tokens < 60


def test_the_skill_block_ends_before_openminions_retry_instruction(plan_checkpoints) -> None:
    """After an invalid reply OpenMinion appends a retry instruction to the system message, with no header."""
    doc = load_skill(plan_checkpoints)
    block = ("[SKILL SNIPPET]\nSkill: Plan with Checkpoints\n\nSkill ID: plan-checkpoints\n\nProcedure:\n"
             "## Step 1 - Restate the goal\nWrite a one-sentence goal statement in user language.\n\n[trunca\n...[truncated]")
    retry = ("\n\nYour previous unified entry response was invalid. Retry now. Do not emit submit_output; "
             "contains 2-5 checkpoints, every task has action and verify, ends with next action.")
    first = observe([_call(block, "plan my rollout", {"content": "ok"})], doc, "plan-checkpoints")
    again = observe([_call(block + retry, "plan my rollout", {"content": "ok"})], doc, "plan-checkpoints")
    assert again.snippet_text == first.snippet_text and again.snippet_tokens == first.snippet_tokens
    assert not any(u.startswith("check:") for u in again.delivered + again.in_other_words)
