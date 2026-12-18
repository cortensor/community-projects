"""Daily Portal probe: one request per model, timeouts are measurements, history feeds the status page."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from night_shift.config import NightShiftConfig
from night_shift.portal_probe import PROBE_MODELS, load_probe_history, run_portal_probe
from night_shift.status_page import collect_status_data, render_status_html
from night_shift.storage import init_db


def _config(tmp_path: Path, monkeypatch, key: str = "test-key") -> NightShiftConfig:
    monkeypatch.setenv("CORTENSOR_API_KEY", key)
    monkeypatch.setenv("NIGHT_SHIFT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("NIGHT_SHIFT_DB_PATH", str(tmp_path / "night_shift.db"))
    return NightShiftConfig.from_env(root=tmp_path)


def _portal(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_each_model_is_probed_once_and_timeouts_are_recorded_not_raised(tmp_path, monkeypatch) -> None:
    cfg = _config(tmp_path, monkeypatch)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["model"])
        assert request.headers["Authorization"] == "Bearer test-key"
        assert request.url.path.endswith("/chat/completions")
        if body["model"] == "qwen":
            raise httpx.ReadTimeout("slow", request=request)
        if body["model"] == "oss-120b":
            return httpx.Response(503, json={"error": "busy"})
        text = "61 active nodes, 2.1 s blocks, 1,234 transactions today."
        finish = "stop"
        if body["model"] == "oss-20b":
            text, finish = "Act", "length"
        return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": finish}]})

    results = run_portal_probe(cfg, client=_portal(handler))

    assert seen == list(PROBE_MODELS)
    by = {r.model: r for r in results}
    assert by["gemma4"].ok and by["gemma4"].grounded
    assert by["oss-20b"].ok and not by["oss-20b"].grounded and by["oss-20b"].finish_reason == "length"
    assert not by["oss-120b"].ok and by["oss-120b"].status_code == 503
    assert by["qwen"].timed_out and by["qwen"].error == "timeout"
    lines = (cfg.runs_dir / "portal-probes.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4


def test_without_a_portal_key_nothing_is_sent(tmp_path, monkeypatch) -> None:
    cfg = _config(tmp_path, monkeypatch, key="")

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - must not run
        raise AssertionError("no request without a key")

    assert run_portal_probe(cfg, client=_portal(handler)) == []
    assert not (cfg.runs_dir / "portal-probes.jsonl").exists()


def test_history_keeps_the_last_probe_per_day_and_the_page_shows_it(tmp_path) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    records = []
    for day in range(1, 10):
        records.append({"at": f"2026-12-{day:02d}T10:30:00+00:00", "model": "gemma4", "ok": True,
                        "timed_out": False, "latency_ms": 39000.0, "grounded": True})
    records.append({"at": "2026-12-09T10:30:00+00:00", "model": "oss-20b", "ok": True, "timed_out": False,
                    "latency_ms": 23600.0, "grounded": False, "finish_reason": "length"})
    records.append({"at": "2026-12-09T11:00:00+00:00", "model": "qwen", "ok": False,
                    "timed_out": True, "latency_ms": 150000.0, "grounded": False, "error": "timeout"})
    (runs / "portal-probes.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    hist = load_probe_history(runs)
    assert [d["date"] for d in hist["days"]] == [f"2026-12-{d:02d}" for d in range(3, 10)]
    assert hist["requests_sent"] == 9  # 3 to 9 Dec gemma4, plus oss-20b and qwen on 9 Dec

    db = tmp_path / "night_shift.db"
    init_db(db)
    page = render_status_html(collect_status_data(db_path=db, runs_dir=runs))
    assert "Cortensor Portal health (daily probe)" in page
    assert "39.0 s · grounded" in page
    assert "no answer in 150 s" in page
    assert "23.6 s · cut off at the token limit" in page


def test_page_states_the_probe_budget_the_probe_actually_uses(tmp_path) -> None:
    from night_shift.portal_probe import PROBE_MAX_TOKENS, PROBE_TIMEOUT_SECONDS

    db = tmp_path / "night_shift.db"
    init_db(db)
    page = render_status_html(collect_status_data(db_path=db, runs_dir=tmp_path))
    assert f"Up to {PROBE_MAX_TOKENS:,} output tokens" in page
    assert f"timeout {PROBE_TIMEOUT_SECONDS:.0f} s" in page
    assert "Up to 300 output tokens" not in page
