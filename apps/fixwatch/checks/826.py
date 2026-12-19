"""#826 session: diff_session_branches hashes session_id/timestamps into refs; carry_forward drops summary refs.

Bug signal: two brand-new empty sessions diff as summary "changed", or a source and its carried-forward
child diff as summary/working_state "changed". Fixed: all those report "same".
Only the diff part (defect 1) is checked; the validation defects (2, 3) are not.
Source: reporter's snippet adapted.
"""
import sys

from openminion.modules.session.fork_restore.branch import carry_forward_branch_fields, diff_session_branches
from openminion.modules.session.storage import SQLiteSessionStore

store = SQLiteSessionStore(":memory:")
source = store.create_session(session_id="source")
empty = store.create_session(session_id="empty")
d1 = {i.field: i.status for i in diff_session_branches(store, left_session_id=source, right_session_id=empty).items}
store.update_summary(source, "source summary", based_on_seq=3)
store.put_working_state(source, state_inline={"task": "keep"})
child = carry_forward_branch_fields(store, source_session_id=source, target_parent_session_id=empty,
                                    fields=["summary", "working_state"])["child_session_id"]
d2 = {i.field: i.status for i in diff_session_branches(store, left_session_id=source, right_session_id=child).items}
ok = d1.get("summary") == "same" and d2.get("summary") == "same" and d2.get("working_state") == "same"
if not ok:
    print(f"BUG: empty-vs-empty={d1} source-vs-child={d2}")
    sys.exit(1)
print(f"FIXED: empty-vs-empty={d1} source-vs-child={d2}")
sys.exit(0)
