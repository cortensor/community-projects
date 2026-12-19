"""What OpenMinion memory does for the reminder ledger's two needs: exact key and expiry (ADR 0007, 0018).

These tests lock what the pinned version does. On 0.1.23 `list` and the key lookup returned expired
records; since 0.1.24 they do not. The ledger stays in SQLite (ADR 0018 says why). If an upgrade makes
one of these fail, re-measure and update BUILDING_BLOCKS.md.
"""

from __future__ import annotations

import pytest

memory = pytest.importorskip("openminion.modules.memory")
store_mod = pytest.importorskip("openminion.modules.memory.storage.sqlite.store")

SCOPE = "project:followthrough:example:repo"
PAST = "2020-01-01T00:00:00Z"
FUTURE = "2099-01-01T00:00:00Z"


def _put(svc, number, expires_at, content="h"):
    svc.upsert_record(scope=SCOPE, record_type="fact", key=f"followthrough/example/repo#{number}",
                      record_patch={"title": f"thread {number}", "content": {"hash": content},
                                    "expires_at": expires_at}, project_id="followthrough:example:repo")


@pytest.fixture
def service(tmp_path):
    svc = memory.MemoryService(store=store_mod.SQLiteMemoryStore(tmp_path / "memory.db"), owns_store=True)
    for number, expires_at in ((5, FUTURE), (6, FUTURE), (7, PAST)):
        _put(svc, number, expires_at)
    yield svc
    svc.close()


def _keys(records):
    return sorted(r.key for r in records)


def _find(service, number):
    return service.find_record_by_normalized_key(scope=SCOPE, record_type="fact",
                                                 normalized_key=f"followthrough/example/repo#{number}")


def test_namespace_ids_reject_slashes(tmp_path):
    """The product requirement's namespace `followthrough/<owner>/<repo>` is not a valid memory namespace id."""
    svc = memory.MemoryService(store=store_mod.SQLiteMemoryStore(tmp_path / "m.db"), owns_store=True)
    with pytest.raises(Exception, match="invalid"):
        svc.upsert_record(scope="project:followthrough/example/repo", record_type="fact", key="k",
                          record_patch={"title": "t", "content": {}})
    svc.close()


def test_list_leaves_out_records_past_expires_at(service):
    listed = service.list(memory.ListQueryOptions(scopes=[SCOPE]))
    assert _keys(listed) == ["followthrough/example/repo#5", "followthrough/example/repo#6"]


def test_key_lookup_is_exact_and_honours_expiry(service):
    assert _find(service, 5).key == "followthrough/example/repo#5"
    assert _find(service, 7) is None  # expired
    assert _find(service, 8) is None  # never written


def test_search_by_full_key_is_not_an_exact_lookup(service):
    found = service.search(memory.SearchQueryOptions(query="followthrough/example/repo#5", scopes=[SCOPE]))
    assert "followthrough/example/repo#6" in _keys(found)


def test_upsert_by_key_keeps_one_live_record(service):
    """Upsert on (scope, type, key) supersedes, so one live record per key."""
    _put(service, 5, FUTURE, content="h2")
    live = [r for r in service.list(memory.ListQueryOptions(scopes=[SCOPE])) if r.key.endswith("#5")]
    assert len(live) == 1 and live[0].content == {"hash": "h2"}
