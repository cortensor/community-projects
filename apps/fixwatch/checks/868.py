"""#868 Security repair child scope overwrites concurrently committed task metadata.

Bug signal: a peer TaskManager (second SQLite connection, same db) commits an unrelated metadata
field while security_repair_child_scope is entering; entering the scope erases that field.
Fixed: the peer field survives entry and exit, and exit still removes the binding.
Source: written from issue text. The peer commit is injected at the scope's
get_latest_checkpoint call (after the old owner's read, before its write); the checkpoint itself is
stubbed because it is irrelevant to the metadata race. A second peer field is committed inside the
scope; cleanup on exit must keep it (accepted fix PR #964, merged 2026-12-03; the scope itself came in #860).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from pathlib import Path
from types import SimpleNamespace

try:
    from openminion.modules.task.project import policy
    scope = policy.security_repair_child_scope
except (ImportError, AttributeError) as exc:
    print(f"security_repair_child_scope not in this version: {exc}")
    sys.exit(3)
from openminion.modules.task.runtime.lifecycle_manager import TaskManager

db = Path("tasks.db").resolve()
manager = TaskManager.for_lifecycle_db(db_path=db)
peer = TaskManager.for_lifecycle_db(db_path=db)
task = manager.create_task(session_id="s1", mode_name="project", goal="repair", agent_id="parent")


class Proxy:
    def __getattr__(self, name):
        return getattr(manager, name)

    def get_latest_checkpoint(self, task_id):
        peer.mutate_task_metadata(task_id=task_id, mutate=lambda m: {**m, "peer_field": "kept"})
        return ("cp-1", {"checkpoint_id": "cp-1"})


policy.ProjectCheckpoint = SimpleNamespace(model_validate=lambda d: SimpleNamespace(checkpoint_id=d["checkpoint_id"]))

with scope(Proxy(), task.task_id, "parent", "child", Path(".")):
    inside = dict(manager.get_task(task.task_id).metadata)
    peer.mutate_task_metadata(task_id=task.task_id, mutate=lambda m: {**m, "peer_exit": "kept"})
after = dict(manager.get_task(task.task_id).metadata)

if "security_repair_child" not in inside:
    print(f"unexpected: binding not written on entry: {sorted(inside)}")
    sys.exit(3)
if "peer_field" not in inside:
    print(f"BUG: entering the scope erased the peer's committed field; keys={sorted(inside)}")
    sys.exit(1)
if "peer_exit" not in after:
    print(f"BUG: cleanup erased a peer field committed inside the scope; keys={sorted(after)}")
    sys.exit(1)
if "security_repair_child" in after or "peer_field" not in after:
    print(f"BUG: exit lost the peer field or kept the binding; keys={sorted(after)}")
    sys.exit(1)
print(f"FIXED: peer fields kept on entry and exit; binding cleared; keys={sorted(after)}")
sys.exit(0)
