"""The in-browser thread check (ADR 0034): same decision path as the labels sweep, over a fake XMLHttpRequest."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import pytest

from followthrough import check

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)
API = "https://api.github.com/repos/o/r"
RATE = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "57", "X-RateLimit-Reset": "1798000000"}


def _user(login: str) -> dict[str, str]:
    return {"login": login}


def _issue(number: int, labels: list[str], *, pr: bool = False, state: str = "open", comments: int = 0) -> dict[str, Any]:
    item = {"number": number, "title": "t", "state": state, "labels": [{"name": n} for n in labels],
            "user": _user("alice"), "author_association": "CONTRIBUTOR", "created_at": "2026-12-01T10:00:00Z",
            "updated_at": "2026-12-02T10:00:00Z", "body": "", "comments": comments}
    if pr:
        item |= {"pull_request": {"merged_at": None}, "draft": False}
    return item


class FakeXHR:
    """Answers from `routes` (url -> (status, body)); records every header the page code sets."""

    routes: ClassVar[dict[str, tuple[int, Any]]] = {}
    sent: ClassVar[list[tuple[str, str]]] = []
    offline = False

    def open(self, method: str, url: str, is_async: bool) -> None:
        assert (method, is_async) == ("GET", False)
        self.url = url.split("?")[0]

    def setRequestHeader(self, key: str, value: str) -> None:
        FakeXHR.sent.append((key, value))

    def send(self) -> None:
        if FakeXHR.offline:
            raise RuntimeError("NetworkError")
        self.status, body = FakeXHR.routes.get(self.url, (404, {"message": "Not Found"}))
        self.statusText = "x"
        self.responseText = json.dumps(body)
        remaining = "0" if self.status == 403 else RATE["X-RateLimit-Remaining"]
        self._headers = {**RATE, "X-RateLimit-Remaining": remaining}

    def getAllResponseHeaders(self) -> str:
        return "\r\n".join(f"{k.lower()}: {v}" for k, v in self._headers.items())


@pytest.fixture(autouse=True)
def fresh() -> None:
    FakeXHR.routes, FakeXHR.sent, FakeXHR.offline = {f"{API}/releases": (200, [])}, [], False


def _run(typed: str) -> dict[str, Any]:
    return json.loads(check.run("o/r", typed, "en", FakeXHR, NOW))


def test_issue_with_status_label_is_decided_by_the_label() -> None:
    FakeXHR.routes |= {f"{API}/issues/7": (200, _issue(7, ["status:maintainer-investigation"])),
                       f"{API}/issues/7/timeline": (200, [])}
    out = _run("#7")
    assert out["ok"] and out["kind"] == "issue" and out["open"]
    assert out["item"]["source"] == "label" and out["item"]["waiting_on"] == "maintainer"
    assert out["status_labels"] == ["status:maintainer-investigation"]
    assert out["line"] and out["action"]
    assert out["rate"] == {"limit": "60", "remaining": "57", "reset": "1798000000"}
    assert out["requests"] == 3  # release, issue, timeline (who acted last in a linked pull request)


def test_open_pull_request_is_decided_from_its_own_activity() -> None:
    FakeXHR.routes |= {f"{API}/issues/8": (200, _issue(8, [], pr=True)), f"{API}/issues/8/timeline": (200, [])}
    out = _run("8")
    assert out["ok"] and out["kind"] == "pr"
    assert out["item"]["source"] == "pr_activity"


def test_only_the_accept_header_is_sent() -> None:
    FakeXHR.routes |= {f"{API}/issues/7": (200, _issue(7, []))}
    _run("7")
    assert {k.lower() for k, _ in FakeXHR.sent} == {"accept"}


def test_closed_thread_gets_no_decision() -> None:
    FakeXHR.routes |= {f"{API}/issues/9": (200, _issue(9, [], state="closed"))}
    out = _run("9")
    assert out["ok"] and not out["open"] and out["item"] is None


@pytest.mark.parametrize(("typed", "setup", "error"), [
    ("abc", None, "invalid"),
    ("0", None, "invalid"),
    ("404", None, "not_found"),
    ("5", "limited", "rate_limited"),
    ("5", "offline", "offline"),
])
def test_errors_are_codes_not_tracebacks(typed: str, setup: str | None, error: str) -> None:
    if setup == "limited":
        FakeXHR.routes = {f"{API}/releases": (403, {"message": "API rate limit exceeded"})}
    if setup == "offline":
        FakeXHR.offline = True
    out = _run(typed)
    assert out == {**out, "ok": False, "error": error}


def test_browser_files_import_without_the_model_sdk() -> None:
    """Pyodide has no OpenMinion: every file the page loads must import with it blocked."""
    from followthrough.config import load

    names = [Path(f).stem for f in load("pages")["check"]["files"] if f.endswith(".py") and "__init__" not in f]
    code = ("import sys; sys.modules['openminion'] = None; sys.path.insert(0, 'src'); "
            + "; ".join(f"import followthrough.{n}" for n in names))
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-600:]
