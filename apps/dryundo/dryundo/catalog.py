"""Load the committed SQLite shop database and labelled migrations."""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

FIXTURE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def repo_root() -> Path:
    override = os.getenv("DRYUNDO_ROOT")
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[1]


def fixtures_dir() -> Path:
    return repo_root() / "fixtures"


def shop_db() -> Path:
    path = fixtures_dir() / "shop.db"
    if not path.is_file():
        raise FileNotFoundError("fixtures/shop.db is missing. Run scripts/build_fixtures.py.")
    return path


@lru_cache(maxsize=1)
def load_labels() -> dict:
    path = fixtures_dir() / "suite" / "labels.json"
    return json.loads(path.read_text(encoding="utf-8"))


def list_cases() -> list[dict]:
    return list(load_labels()["cases"])


def get_case(fixture_id: str) -> dict:
    if not FIXTURE_ID.match(fixture_id or ""):
        raise KeyError(fixture_id)
    for case in list_cases():
        if case["id"] == fixture_id:
            folder = fixtures_dir() / "suite" / fixture_id
            loaded = dict(case)
            loaded["up_sql"] = (folder / "up.sql").read_text(encoding="utf-8")
            loaded["down_sql"] = (folder / "down.sql").read_text(encoding="utf-8")
            return loaded
    raise KeyError(fixture_id)
