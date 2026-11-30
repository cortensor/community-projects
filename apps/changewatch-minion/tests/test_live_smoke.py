"""Live-model smoke test.

Skipped unless CHANGEWATCH_LIVE=1 and a local model server answers.
Two routes are recognised, matching the README:

- llama.cpp behind the schema shim (http://127.0.0.1:8081/health) —
  selects the project's `.openminion-llama` home;
- Ollama (http://127.0.0.1:11434/api/tags) — the default home.

This is the one test that proves the pipeline talks to a real model;
everything else in the suite is deterministic. On a small CPU-only host
a full pipeline run takes tens of minutes; the test inherits that.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("CHANGEWATCH_LIVE") != "1",
    reason="set CHANGEWATCH_LIVE=1 to run the live-model smoke test",
)

_PROJECT = Path(__file__).resolve().parent.parent


def _up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _select_route() -> str | None:
    if _up("http://127.0.0.1:8081/health"):
        os.environ.setdefault(
            "OPENMINION_HOME", str(_PROJECT / ".openminion-llama")
        )
        os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "local-no-key")
        return "llama.cpp via schema shim"
    if _up("http://127.0.0.1:11434/api/tags"):
        return "ollama"
    return None


def test_full_pipeline_on_fixture(fixture_repo: Path, tmp_path: Path) -> None:
    route = _select_route()
    if route is None:
        pytest.skip("no local model server reachable (shim or ollama)")
    from changewatch.pipeline import run_changewatch

    out = tmp_path / "report.md"
    summary = run_changewatch(
        str(fixture_repo),
        "v1..v2",
        str(out),
        approve_writes=True,
        provider_label=f"{route} / qwen2.5-1.5b (live smoke test)",
        log_path=str(tmp_path / "run.log"),
    )
    assert summary["published"] is True
    text = out.read_text(encoding="utf-8")
    assert "ChangeWatch" in text
    assert "pricing" in text.lower()
    json.dumps(summary["report"])  # report model stays JSON-serialisable
