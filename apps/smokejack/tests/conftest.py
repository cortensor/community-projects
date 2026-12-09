import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_SERVER = ROOT / "fixtures" / "mcp" / "tiny_server.py"

SCHEMA = """CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, turn_id TEXT NOT NULL,
    event_type TEXT NOT NULL, timestamp REAL NOT NULL, schema_version TEXT NOT NULL,
    event_id TEXT NOT NULL, trace_key TEXT, invocation_id TEXT, execution_id TEXT,
    agent_id TEXT, mode TEXT, data TEXT NOT NULL)"""


def make_telemetry_db(home: Path, events: list[tuple[str, str, float, dict]]) -> Path:
    """events: (session_id, event_type, timestamp, data)"""
    db = home / ".openminion" / "telemetry" / "telemetry.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.execute(SCHEMA)
    for i, (sid, etype, ts, data) in enumerate(events):
        conn.execute(
            "INSERT INTO events (session_id, turn_id, event_type, timestamp, schema_version, event_id, data) "
            "VALUES (?, 't', ?, ?, '1', ?, ?)", (sid, etype, ts, f"e{i}", json.dumps(data)))
    conn.commit()
    conn.close()
    return db


@pytest.fixture
def telemetry_home(tmp_path):
    home = tmp_path / "home"
    make_telemetry_db(home, [
        ("sdk-tool-example::conv:x:1", "llm.call.completed", 100.0, {"purpose": "entry", "tool_schema_count": 0}),
        ("sdk-tool-example::conv:x:1", "llm.call.completed", 101.0, {"purpose": "freshness", "tool_schema_count": 3}),
        ("sdk-tool-example::conv:x:1", "agent.turn.completed", 102.0, {"status": "completed"}),
        ("other-session::conv:y:2", "tool.execution.completed", 103.0, {"tool_name": "lookup_order", "status": "succeeded"}),
    ])
    return home


@pytest.fixture
def agents_template(tmp_path):
    """A minimal agents.json that OpenMinion's parser accepts. It holds no secrets."""
    from openminion.base.config import OpenMinionConfig

    cfg = OpenMinionConfig().to_dict()
    cfg["default_agent"] = "openminion"
    cfg["agents"] = {"openminion": {
        "name": "openminion", "provider": "openrouter", "default_channel": "console",
        "model_connections": {"openrouter": {
            "default": True, "display_name": "OpenRouter", "models": ["test/model"], "provider": "openrouter",
            "provider_config_overrides": {"api_key": "", "api_key_env": "OPENROUTER_API_KEY",
                                          "base_url": "https://openrouter.ai/api/v1"}}}}}
    path = tmp_path / "template" / "agents.json"
    path.parent.mkdir()
    path.write_text(json.dumps(cfg, indent=2))
    return path


@pytest.fixture
def server_command():
    return [sys.executable, str(FIXTURE_SERVER)]
