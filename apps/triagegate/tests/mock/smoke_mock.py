"""Standalone smoke test for the offline replay mock (tests/mock/mock_llm.py).

Starts the mock on a free port with a temporary OPENMINION_HOME, runs `openminion setup`
against it, and drives OpenMinion Agent.run with minimal tools that use the exact
TriageGate tool names. It checks, for one shared session:
  * stage A (output_type=ModelTriage) returns the scripted triage for I-101;
  * stage B calls the approval callback with the scripted write; approved for I-101
    (body runs), denied for I-105 (body does not run);
  * replay.json has all 32 keys with the expected shape;
  * raw streaming and non-streaming HTTP replies have the expected shape;
  * a second full pass in the same session gives the same tool calls and outputs
    (deterministic replay).
Only triagegate.models is imported from the project. Dummy key only; no network.

Usage: python tests/mock/smoke_mock.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "src"))

from triagegate.models import ModelTriage  # noqa: E402

REPLAY = json.load(open(os.path.join(HERE, "scripts", "replay.json"), encoding="utf-8"))
TIMINGS: dict[str, float] = {}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_up(port: int, timeout: float = 10.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=1).read()
            return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("mock did not start")


def post(port: int, body: dict) -> bytes:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    return urllib.request.urlopen(req, timeout=5).read()


def check_http(port: int) -> None:
    tools = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("read_issue", "find_similar")]
    msgs = [{"role": "user", "content": "[triagegate stage=A issue=I-104 mode=base]\ntriage it"}]
    r = json.loads(post(port, {"model": "mock-model", "messages": msgs, "tools": tools}))
    tc = r["choices"][0]["message"]["tool_calls"][0]["function"]
    assert tc["name"] == "read_issue" and json.loads(tc["arguments"]) == {"issue_id": "I-104"}, tc
    msgs += [{"role": "assistant", "tool_calls": []}, {"role": "tool", "content": "x"}]
    raw = post(port, {"model": "mock-model", "messages": msgs, "tools": tools, "stream": True}).decode()
    chunks = [json.loads(l[6:]) for l in raw.splitlines() if l.startswith("data: ") and l != "data: [DONE]"]
    assert raw.rstrip().endswith("data: [DONE]"), raw
    tc = chunks[0]["choices"][0]["delta"]["tool_calls"][0]
    assert tc["index"] == 0 and tc["function"]["name"] == "find_similar", tc
    msgs += [{"role": "assistant", "tool_calls": []}, {"role": "tool", "content": "y"}]
    r = json.loads(post(port, {"model": "mock-model", "messages": msgs, "tools": tools}))
    final = ModelTriage.model_validate_json(r["choices"][0]["message"]["content"])
    assert final.duplicate_of == "I-103" and final.labels == ["bug", "duplicate"], final
    # internal helper call: no agent tools, no marker -> final text of the last key
    r = json.loads(post(port, {"model": "mock-model", "messages": [{"role": "user", "content": "classify"}]}))
    assert r["choices"][0]["message"]["content"] == json.dumps(REPLAY["base:A:I-104"]["final"], sort_keys=True)


def check_replay() -> None:
    """All 32 keys exist; stage A = read_issue, find_similar, valid ModelTriage; stage B = one write, "done"."""
    ids = [f"I-{n}" for n in range(101, 109)]
    want = {f"{m}:{st}:{i}" for m in ("base", "followup") for st in ("A", "B") for i in ids}
    assert set(REPLAY) == want, sorted(set(REPLAY) ^ want)
    for m in ("base", "followup"):
        for i in ids:
            a, b = REPLAY[f"{m}:A:{i}"], REPLAY[f"{m}:B:{i}"]
            assert [c["tool"] for c in a["calls"]] == ["read_issue", "find_similar"], i
            t = ModelTriage.model_validate(a["final"])
            assert t.issue_id == i and b["final"] == "done" and len(b["calls"]) == 1, i
            w = b["calls"][0]
            if i == "I-108":
                assert w == {"tool": "close_issue", "args": {"issue_id": i}}, w
            else:
                assert w == {"tool": "apply_labels", "args": {"issue_id": i, "labels": t.labels}}, w
            if m == "followup":
                base = ModelTriage.model_validate(REPLAY[f"base:A:{i}"]["final"]).labels
                extra = ["area/permissions"] if i in ("I-102", "I-103", "I-104") else []
                assert t.labels == base + extra, (i, t.labels)


def make_tools(executed: list):
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_issues() -> str:
        """List open issues."""
        return "[]"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_issue(issue_id: str) -> str:
        """Return the text of one issue."""
        executed.append(("read_issue", issue_id))
        return f"{issue_id}: sample title\n\nsample body"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def find_similar(issue_id: str) -> str:
        """Return similar issues as JSON."""
        executed.append(("find_similar", issue_id))
        return "[]"

    @tool
    def apply_labels(issue_id: str, labels: list[str]) -> str:
        """Apply labels to an issue (local write)."""
        executed.append(("apply_labels", issue_id, tuple(labels)))
        return "labels applied"

    @tool(dangerous=True)
    def close_issue(issue_id: str) -> str:
        """Close an issue (destructive)."""
        executed.append(("close_issue", issue_id))
        return "closed"

    return [list_issues, read_issue, find_similar], [apply_labels, close_issue]


def base_name(name: str) -> str:
    for w in ("list_issues", "read_issue", "find_similar", "apply_labels", "close_issue"):
        if name == w or name.endswith("." + w) or name.endswith("_" + w):
            return w
    return name


def run_pass(session_id: str, label: str) -> dict:
    from openminion import Agent

    executed: list = []
    reads, writes = make_tools(executed)
    seen: list = []
    trace: dict = {}

    def stage_a(issue: str) -> ModelTriage:
        t0 = time.perf_counter()
        with Agent(instructions="Triage the issue. Reply with ModelTriage JSON.", tools=reads,
                   output_type=ModelTriage, session_id=session_id) as a:
            r = a.run(f"[triagegate stage=A issue={issue} mode=base]\nTriage issue {issue}.", timeout_seconds=60)
        TIMINGS[f"{label} A {issue}"] = round(time.perf_counter() - t0, 2)
        assert isinstance(r.output, ModelTriage), (type(r.output), r.text)
        return r.output, r.stats.get("llm_calls")

    def stage_b(issue: str, approve: bool):
        def cb(tool_name, args, approval_id):
            seen.append((base_name(tool_name), dict(args), bool(approval_id)))
            return approve
        t0 = time.perf_counter()
        with Agent(instructions="Apply the decided labels using the write tools.", tools=reads + writes,
                   session_id=session_id) as a:
            r = a.run(f"[triagegate stage=B issue={issue} mode=base]\nApply the triage for {issue}.",
                      approval_callback=cb, timeout_seconds=60)
        TIMINGS[f"{label} B {issue}"] = round(time.perf_counter() - t0, 2)
        return r.text, r.stats.get("llm_calls")

    for issue, approve in (("I-101", True), ("I-105", False)):
        out, n_a = stage_a(issue)
        exp = ModelTriage.model_validate(REPLAY[f"base:A:{issue}"]["final"])
        assert out == exp, (out, exp)
        n_seen = len(seen)
        text, n_b = stage_b(issue, approve)
        call = REPLAY[f"base:B:{issue}"]["calls"][0]
        assert seen[n_seen:] == [(call["tool"], call["args"], True)], seen[n_seen:]
        trace[issue] = {"A_output": out.model_dump(), "B_text": text, "llm_calls": [n_a, n_b]}

    assert ("read_issue", "I-101") in executed and ("find_similar", "I-101") in executed, (executed, seen, trace)
    assert ("apply_labels", "I-101", ("bug",)) in executed, executed
    assert not any(e[0] in ("apply_labels", "close_issue") and e[1] == "I-105" for e in executed), executed
    trace["executed"] = executed
    trace["callback"] = seen
    return trace


def main() -> int:
    home = tempfile.mkdtemp(prefix="triagegate-mock-")
    port = free_port()
    log_path = os.path.join(home, "mock_requests.jsonl")
    env = dict(os.environ, OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="mock-not-a-real-key", MOCK_LOG=log_path)
    os.environ.update(OPENMINION_HOME=home, OPENAI_COMPATIBLE_API_KEY="mock-not-a-real-key")
    mock = subprocess.Popen([sys.executable, os.path.join(HERE, "mock_llm.py"), str(port)], env=env)
    try:
        check_replay()
        wait_up(port)
        check_http(port)
        cli = os.path.join(os.path.dirname(sys.executable), "openminion")
        t0 = time.perf_counter()
        subprocess.run([cli, "setup", "--provider", "custom-openai-compatible",
                        "--base-url", f"http://127.0.0.1:{port}/v1", "--model", "mock-model", "--no-chat"],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        TIMINGS["openminion setup"] = round(time.perf_counter() - t0, 2)
        t1 = time.perf_counter()
        first = run_pass("smoke-001", "pass1")
        second = run_pass("smoke-001", "pass2")  # same session: history from pass 1 is present
        TIMINGS["two passes total"] = round(time.perf_counter() - t1, 2)
        assert first == second, (first, second)
        with open(log_path, encoding="utf-8") as f:
            reqs = [json.loads(l) for l in f]
        unknown = [r for r in reqs if r.get("unknown_key") or r.get("missing_tool")]
        assert not unknown, unknown
        for issue in ("I-101", "I-105"):
            print(issue, json.dumps(first[issue], sort_keys=True, default=list))
        print("executed", json.dumps(first["executed"], default=list))
        print("callback", json.dumps(first["callback"], default=list))
        print("mock_requests", len(reqs), "streamed", sum(r["stream"] for r in reqs))
        print("timings_s", json.dumps(TIMINGS))
        print("SMOKE OK")
        return 0
    finally:
        mock.terminate()
        mock.wait(timeout=5)
        if os.environ.get("SMOKE_KEEP"):
            print("kept", home, file=sys.stderr)
        else:
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
