"""The capture proxy: marker detection and request recording over real HTTP."""

from __future__ import annotations

import json

import httpx
import pytest

from runbook_router.capture_proxy import CaptureProxy, markers_in


def test_markers_in_finds_each_marker_once():
    payload = {"messages": [{"content": '<!--marker:RB-01S--> x <!--marker:RB-01E--> <!--marker:RB-01S-->'}]}
    assert markers_in(payload) == ["RB-01S", "RB-01E"]


def test_proxy_records_the_request_body():
    with CaptureProxy(mode="fixture") as proxy:
        response = httpx.post(
            proxy.base_url + "/chat/completions",
            json={
                "model": "fixture",
                "messages": [
                    {"role": "system", "content": "be brief"},
                    {"role": "user", "content": "<!--marker:RB-07S--> webhook 500s <!--marker:RB-07E-->"},
                ],
            },
            timeout=10,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["choices"][0]["message"]["content"]
        assert proxy.store.calls == 1
        assert proxy.store.markers() == ["RB-07S", "RB-07E"]


def test_proxy_serves_the_fixture_answer():
    with CaptureProxy(mode="fixture") as proxy:
        body = {
            "model": "fixture",
            "messages": [
                {
                    "role": "user",
                    "content": (
                        '<runbook skill_id="rb-x" version="v1">\n## Replay\n\nReplay only after the ratio is below 0.5%.\n</runbook>\n\n'
                        "QUESTION: when can I replay?"
                    ),
                }
            ],
        }
        reply = httpx.post(proxy.base_url + "/chat/completions", json=body, timeout=10).json()
        content = json.loads(reply["choices"][0]["message"]["content"])
        assert content["status"] == "answered"
        assert content["citations"][0]["heading"] == "Replay"


def test_proxy_reset_clears_records():
    with CaptureProxy(mode="fixture") as proxy:
        httpx.post(proxy.base_url + "/chat/completions", json={"messages": []}, timeout=10)
        proxy.store.reset()
        assert proxy.store.calls == 0


def test_proxy_dump_writes_one_line_per_call(tmp_path):
    with CaptureProxy(mode="fixture") as proxy:
        httpx.post(proxy.base_url + "/chat/completions", json={"messages": []}, timeout=10)
        path = tmp_path / "capture.jsonl"
        proxy.store.dump(str(path))
    lines = path.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0])["path"].endswith("/chat/completions")
