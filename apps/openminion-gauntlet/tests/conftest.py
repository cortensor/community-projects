import pytest


@pytest.fixture()
def tmp_store(tmp_path, monkeypatch):
    from gauntlet import store

    monkeypatch.setattr(store, "DB_PATH", tmp_path / "g.db")
    monkeypatch.setattr(store.connect, "__defaults__", (tmp_path / "g.db",))
    return store
