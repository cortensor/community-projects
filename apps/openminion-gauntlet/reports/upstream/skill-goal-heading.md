# Issue draft

**Title:** skill: `skill test` asks for `## Goal`, then reports a `## Goal` section as missing

## Summary

When a `SKILL.md` has no purpose section, `openminion skill test` warns:

```
missing purpose/goal section (`## Purpose` or `## Goal`)
```

Following the second suggestion does not clear the warning. A skill with `## Goal` gets the same warning, because `normalize_section_name()` maps `purpose` to `summary` but has no entry for `goal`, and the harness only checks for `summary`.

The project's own example `examples/agents/hello/SKILLS/hello/SKILL.md` uses `## Goal` and `## Procedure` and gets both "missing" warnings from `skill test`. (For that file there is a second cause: its `# Skill: Hello Greeting` title makes the parser flatten every `##` section into the title, by design per `test_mixed_h1_then_h2_emits_flatten_warning`. This issue is only about the `Goal` alias.)

## Environment

- OpenMinion 0.1.26 (PyPI); rechecked on current `dev` at `8744a8a0` (2026-12-12): `normalize_section_name()` still maps only `purpose`
- macOS 15, Python 3.11

## Steps to reproduce

```bash
mkdir -p /tmp/goal-skill
cat > /tmp/goal-skill/SKILL.md <<'EOF'
---
name: goal-skill
description: Says hello.
---

## Goal
Say hello.

## Procedure
1. Greet the user.
EOF
openminion skill test /tmp/goal-skill
```

Replace `## Goal` with `## Purpose` and run it again for comparison.

## Expected

Both files pass with no `missing purpose/goal section` warning, since the warning names both headings.

## Actual

- `## Purpose`: no missing-section warning
- `## Goal`: `missing purpose/goal section (`## Purpose` or `## Goal`)`

## Cause

`src/openminion/modules/skill/runtime/parser.py`, `normalize_section_name()`: the alias map has `"purpose": "summary"` and no `"goal"` entry. `modules/skill/diagnostics/harness.py` sets `has_goal = "summary" in sections`.

## Impact

Skill authors who follow the harness's own advice keep getting the warning, and the bundled hello example fails its own conformance message. Low severity; it affects `skill test` output and any tooling that reads `summary` from parsed sections.

## Proposed fix (bounded)

Add `"goal": "summary"` to the alias map in `normalize_section_name()` and one parser regression test for `## Goal` (H2-first) and `# Goal` (H1). No change to the harness message, the H1-flatten behavior or the hello example. I have the change and test ready locally (the new test fails without the alias, 41 parser tests pass with it). Happy to open the PR against `dev` if this scope works for you.

Found with Gauntlet's `skills.suggested_headings` probe (Cortensor Hackathon #5): https://github.com/codeswithroh/openminion-gauntlet

---

# PR draft

**Title:** skill: treat a `Goal` heading as the summary section

Fixes #<issue>.

`skill test` tells authors to add `## Purpose` or `## Goal`, but only `purpose` was aliased to `summary`, so a `## Goal` section was still reported missing. This adds `"goal": "summary"` to `normalize_section_name()`.

- `src/openminion/modules/skill/runtime/parser.py`: one alias entry
- `tests/skill/test_parser.py`: `test_goal_heading_is_the_summary_section` covers `## Goal` (H2-first) and `# Goal` (H1)

Test run: `pytest tests/skill/test_parser.py` passes 41 tests; the new test fails without the change.
