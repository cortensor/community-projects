"""#868 Security repair child scope overwrites concurrently committed task metadata.

Accepted fix: PR #964 (merged 2026-12-03, mutate_task_metadata on entry and cleanup). The scope
itself came in #860, after 0.1.24, so 0.1.24 exits 3.
Bug signal, two halves, both tested:
- entry: a peer TaskManager (second SQLite connection, same db) commits `peer_field` inside the
  scope's get_latest_checkpoint call, after the old code's get_task and before its write. The old
  entry write erases it.
- cleanup: the peer commits `peer_exit` once cleanup has started. In the old code that is right after
  the finally block's get_task returns, before its update_task_metadata. The fixed cleanup is one
  mutate_task_metadata call with no such window, so there the peer commits just before that call.
  The old cleanup write erases `peer_exit`.
Fixed: both peer fields survive and the binding is cleared on exit. Both proxy hooks must be hit, else exit 3.
Not checked: real concurrent threads or processes (the interleaving is forced through a proxy).
Source: written from the issue text and the #964 diff. The checkpoint is stubbed because it is
irrelevant to the metadata race.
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
state = {"exiting": False, "exit_write": False, "entry_write": False}


def peer_exit_write(task_id):
    if state["exiting"] and not state["exit_write"]:
        state["exit_write"] = True
        peer.mutate_task_metadata(task_id=task_id, mutate=lambda m: {**m, "peer_exit": "kept"})


class Proxy:
    def __getattr__(self, name):
        return getattr(manager, name)

    def get_latest_checkpoint(self, task_id):
        state["entry_write"] = True
        peer.mutate_task_metadata(task_id=task_id, mutate=lambda m: {**m, "peer_field": "kept"})
        return ("cp-1", {"checkpoint_id": "cp-1"})

    def get_task(self, task_id):
        found = manager.get_task(task_id)
        peer_exit_write(task_id)  # old cleanup: after its read, before its write
        return found

    def mutate_task_metadata(self, *, task_id, mutate):
        peer_exit_write(task_id)  # fixed cleanup is one atomic call, so the peer can only go first
        return manager.mutate_task_metadata(task_id=task_id, mutate=mutate)


policy.ProjectCheckpoint = SimpleNamespace(model_validate=lambda d: SimpleNamespace(checkpoint_id=d["checkpoint_id"]))

with scope(Proxy(), task.task_id, "parent", "child", Path(".")):
    inside = dict(manager.get_task(task.task_id).metadata)
    state["exiting"] = True
after = dict(manager.get_task(task.task_id).metadata)

if "security_repair_child" not in inside:
    print(f"unexpected: binding not written on entry: {sorted(inside)}")
    sys.exit(3)
if not state["entry_write"]:
    print(f"unexpected: entry never called get_latest_checkpoint; keys={sorted(inside)}")
    sys.exit(3)
if not state["exit_write"]:
    print(f"unexpected: cleanup made no get_task or mutate_task_metadata call; keys={sorted(after)}")
    sys.exit(3)
if "security_repair_child" in after:
    print(f"unexpected: binding not cleared on exit; keys={sorted(after)}")
    sys.exit(3)
bugs = []
if "peer_field" not in inside:
    bugs.append(f"entering the scope erased the peer's committed field; keys={sorted(inside)}")
if "peer_exit" not in after:
    bugs.append(f"cleanup erased a peer field committed during cleanup; keys={sorted(after)}")
if "peer_field" in inside and "peer_field" not in after:
    bugs.append(f"cleanup erased the entry peer field; keys={sorted(after)}")
for line in bugs:
    print(f"BUG: {line}")
if bugs:
    sys.exit(1)
print(f"FIXED: peer fields kept on entry and during cleanup; binding cleared; keys={sorted(after)}")
sys.exit(0)
