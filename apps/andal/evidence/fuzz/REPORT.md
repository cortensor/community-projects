# Andal contract fuzz

Deterministic: every seed request (mirroring an OpenMinion internal call) x every mutation of its golden response. Cell = raw usable → usable after Andal (Y/N); `-` = not applicable; `!!` = violation. Usable = passes `is_usable`, tool arguments are a JSON string valid against the offered schema, and any task_update passes OpenMinion's apply-time checks.

| mutation | expected | closure_judge | task_update | two_tools | json_format |
|---|---|---|---|---|---|
| golden | repairable | Y→Y | Y→Y | Y→Y | Y→Y |
| args_trailing_comma | repairable | N→Y | N→Y | N→Y | N→Y |
| args_python_repr | repairable | N→Y | N→Y | N→Y | N→Y |
| args_python_literals | repairable | N→Y | - | N→Y | N→Y |
| args_as_object | repairable | N→Y | N→Y | N→Y | - |
| text_tag_block | repairable | N→Y | N→Y | N→Y | - |
| text_whole_json | repairable | N→Y | N→Y | N→Y | - |
| text_json_fence | repairable | N→Y | N→Y | N→Y | N→Y |
| text_tool_calls_list | repairable | N→Y | N→Y | N→Y | - |
| text_args_as_string | repairable | N→Y | N→Y | N→Y | - |
| text_tag_titlecase_comma | repairable | N→Y | N→Y | N→Y | - |
| name_wrong_case | repairable | N→Y | N→Y | N→Y | - |
| name_extra_spaces | repairable | N→Y | N→Y | N→Y | - |
| name_namespaced | repairable | N→Y | N→Y | N→Y | - |
| null_optional | repairable | N→Y | N→Y | N→Y | - |
| extra_unknown_keys | repairable | N→Y | N→Y | N→Y | - |
| scalars_as_strings | repairable | N→Y | N→Y | N→Y | - |
| forced_args_as_content | repairable | N→Y | N→Y | - | - |
| forced_args_fenced | repairable | N→Y | N→Y | - | - |
| task_contract_broken | repairable | - | N→Y | - | - |
| unknown_tool | must_reject | N→N | N→N | N→N | - |
| unknown_tool_in_tag | must_reject | N→N | N→N | N→N | - |
| unknown_tool_whole_json | must_reject | N→N | N→N | N→N | - |
| prose_embedded | must_reject | N→N | N→N | N→N | N→N |
| tag_then_prose | must_reject | N→N | N→N | N→N | - |
| two_objects | must_reject | N→N | N→N | N→N | N→N |
| empty_length | must_reject | N→N | N→N | N→N | N→N |
| refusal_prose | must_reject | N→N | N→N | N→N | N→N |

## Totals

- all rows: raw usable 4/88 → Andal usable 60/88
- repairable: raw usable 4/60 → Andal usable 60/60 (100%)
- must_reject promoted: 0/28 (must be 0)
- crashes: 0

## Violations

None.
