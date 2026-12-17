"""`starter trial`: one keyless request to the public Cortensor router's trial route.

OpenMinion cannot reach this route itself (its Cortensor provider rewrites /api/v1/
to /api/v2/, and the trial route is v1 only), so this goes direct with httpx. The
router allows one trial request per 15 minutes, so this is a wiring check, not a
way to run an agent.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from .portal import fetch_router_about

TRIAL_URL = "https://router1-m1.cortensor.app/api/v1/trial/completions"


@dataclass
class TrialResult:
    status: int | None
    seconds: float
    text: str
    task_id: str
    error: str


def run_trial(client: httpx.Client, prompt: str = "Reply with exactly one word: pong", wait_seconds: int = 330) -> TrialResult:
    session = 133
    try:
        about = fetch_router_about(client)
        session = about.completion_session or session
    except (httpx.HTTPError, ValueError):
        pass
    payload = {
        "session_id": session,
        "prompt": f"user: {prompt}\n\nassistant:",
        "max_tokens": 64,
        "temperature": 0.2,
        "stream": False,
        "timeout": wait_seconds - 30,
        "precommit_timeout": wait_seconds - 90,
    }
    started = time.monotonic()
    try:
        response = client.post(TRIAL_URL, json=payload, timeout=wait_seconds)
    except httpx.HTTPError as exc:
        return TrialResult(None, round(time.monotonic() - started, 1), "", "", f"{type(exc).__name__}: {exc}")
    seconds = round(time.monotonic() - started, 1)
    text, task_id, error = "", "", ""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        choices = body.get("choices") or []
        if choices and isinstance(choices[0], dict):
            text = str(choices[0].get("text") or (choices[0].get("message") or {}).get("content") or "")
        task_id = str(body.get("task_id") or body.get("id") or "")
        if body.get("error"):
            error = str(body.get("error"))[:300]
    elif response.status_code >= 400:
        error = f"HTTP {response.status_code} (non-JSON body)"
    return TrialResult(response.status_code, seconds, text.strip(), task_id, error)
