"""A scripted, OpenAI-compatible stand-in for a model, for keyless tests only.

It is NOT an AI. It walks the SimFix workflow in a fixed order and takes the
patch text from each task's task.json ("mock_fix"). It lets the tests drive the
real OpenMinion runtime (policy gate, tools, subagent, structured output)
end to end without an API key. Real runs use a real provider; see README.

Every request is appended to a JSONL log so the probes can count model calls.
"""
from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def _defaults_from_schema(schema: dict) -> dict:
    defs = schema.get("$defs", {})
    out: dict[str, Any] = {}
    props = schema.get("properties", {})
    for name, p in props.items():
        if "$ref" in p:
            p = {**defs.get(p["$ref"].split("/")[-1], {}), **{k: v for k, v in p.items() if k != "$ref"}}
        if "default" in p:
            out[name] = p["default"]
        elif name in schema.get("required", []):
            t = p.get("type")
            if "enum" in p:
                out[name] = p["enum"][0]
            elif t == "number":
                out[name] = 0.9
            elif t == "integer":
                out[name] = 0
            elif t == "boolean":
                out[name] = False
            elif t == "array":
                out[name] = []
            elif t == "object":
                out[name] = {}
            else:
                out[name] = ""
    if "confidence" in props and "confidence" not in out:
        out["confidence"] = 0.9
    if "items" in props and "items" not in out:
        out["items"] = []
    return out


class Script:
    def __init__(self, tasks_dir: Path, mode: str = "fix") -> None:
        self.tasks_dir = Path(tasks_dir)
        # fix | wrong_first (first patch is wrong, second right) |
        # raw_json (final answer is bare JSON, no REPORT: prefix) | same_purpose (re-run sim with same args)
        self.mode = mode

    def task_fix(self, task: str) -> dict:
        return json.loads((self.tasks_dir / task / "task.json").read_text())["mock_fix"]


def _history(msgs: list[dict]) -> tuple[list[str], list[str]]:
    called: list[str] = []
    results: list[str] = []
    for m in msgs:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                called.append(tc.get("function", {}).get("name", ""))
            c = m.get("content")
            if isinstance(c, str) and c.strip().startswith("{") and "tool_calls" in c:
                try:
                    for tc in json.loads(c).get("tool_calls", []):
                        called.append(tc.get("name", ""))
                except ValueError:
                    pass
        if m.get("role") == "tool":
            c = m.get("content")
            c = c if isinstance(c, str) else json.dumps(c)
            try:  # OpenMinion wraps tool output as {"status":..,"outputs":{"data": "..."}}
                env = json.loads(c)
                data = (env.get("outputs") or {}).get("data")
                if isinstance(data, str):
                    c = data
                elif env.get("status") not in (None, "success"):
                    c = f"{env.get('status')}: {env.get('summary', '')} {env.get('error', '')}"
            except (ValueError, AttributeError):
                pass
            results.append(c)
    return called, results


def _text(msgs: list[dict], role: str) -> str:
    parts = []
    for m in msgs:
        if m.get("role") == role:
            c = m.get("content")
            parts.append(c if isinstance(c, str) else json.dumps(c))
    return "\n".join(parts)


def _last_sim_status(text: str) -> str:
    found = re.findall(r"status: (pass|fail|compile_error|timeout|no_result|tool_missing)", text)
    return found[-1] if found else ""


def _declined(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in ("approval denied", "declined", "denied by", "not approved", "policy_denied"))


def decide(req: dict, script: Script) -> tuple[str, Any]:
    """Return ("tool", (name, args)) or ("text", str)."""
    tools = {t["function"]["name"]: t["function"] for t in req.get("tools", [])}
    msgs = req.get("messages", [])
    system = _text(msgs, "system")
    called, results = _history(msgs)
    alltext = system + "\n" + _text(msgs, "user") + "\n" + "\n".join(results)
    m = re.search(r"task: (\w+)", alltext) or re.search(r"Task `(\w+)`", alltext)
    task = m.group(1) if m else ""

    is_reviewer = "REVIEWER subagent" in system
    is_main = "You are SimFix" in system

    status_src = "\n".join(results) if _last_sim_status("\n".join(results)) else _text(msgs, "user")

    def fix_report_json() -> str:
        passed = _last_sim_status(status_src) == "pass"
        declined = _declined("\n".join(results))
        fix = script.task_fix(task) if task else {}
        status = "fixed" if passed else ("patch_declined" if declined else "not_fixed")
        prefix = "" if script.mode == "raw_json" else "REPORT: "
        return prefix + json.dumps({
            "status": status, "root_cause": f"[mock] scripted root cause for {task}",
            "file": fix.get("file", "dut.v"),
            "summary_of_change": f"[mock] replaced `{fix.get('old', '')}`" if passed else "",
            "reviewer_verdict": "accept" if re.search(r"verdict\W+accept", alltext) else ""})

    def verdict_json() -> str:
        ok = _last_sim_status(status_src) == "pass"
        prefix = "" if script.mode == "raw_json" else "VERDICT: "
        return prefix + json.dumps({"verdict": "accept" if ok else "reject",
                           "reason": "[mock] testbench passes and only the design changed." if ok
                           else "[mock] testbench still fails."})

    def final_text() -> str:
        if is_reviewer:
            return verdict_json()
        if is_main:
            return fix_report_json()
        return "[mock] done"

    if set(tools) == {"submit_output"}:
        schema = tools["submit_output"].get("parameters", {})
        title = schema.get("title", "")
        if title == "ClosureJudgment":
            # a judge that accepts the agent's own candidate answer when the context shows it
            cand = re.search(r"action_summary: ((?:REPORT: |VERDICT: )?\{[^\n]*\})", system + "\n" + _text(msgs, "user"))
            answer = cand.group(1) if cand else final_text()
            return "tool", ("submit_output", {"satisfied": True, "next_action": "close",
                                              "reason": "[mock] task complete", "final_answer": answer})
        return "tool", ("submit_output", _defaults_from_schema(schema))

    if not tools or not (set(tools) & {"run_testbench", "show_diff", "propose_patch"}):
        if is_main or is_reviewer:
            return "text", final_text()

    if "REVIEWER subagent" in system and "show_diff" in tools:
        if "show_diff" not in called:
            return "tool", ("show_diff", {})
        if "run_testbench" not in called:
            return "tool", ("run_testbench", {"purpose": "review"})
        return "text", verdict_json()

    if "run_testbench" in tools and "propose_patch" in tools:
        n_sim = called.count("run_testbench")
        n_patch = called.count("propose_patch")
        last_patch_declined = bool(n_patch) and _declined("\n".join(results[-1:]))
        if n_sim == 0:
            return "tool", ("run_testbench", {"purpose": "baseline"})
        if "read_spec" not in called:
            return "tool", ("read_spec", {})
        if "read_source" not in called:
            return "tool", ("read_source", {"file": "dut.v"})
        if last_patch_declined:
            return "text", fix_report_json()
        fix = script.task_fix(task)
        if n_patch == 0:
            if script.mode == "wrong_first":
                # a deliberately wrong first attempt: valid edit, does not fix the bug
                return "tool", ("propose_patch", {"file": fix["file"], "old": fix["old"],
                                                  "new": fix["old"] + " // attempt 1",
                                                  "reason": "[mock] first attempt"})
            return "tool", ("propose_patch", {"file": fix["file"], "old": fix["old"], "new": fix["new"],
                                              "reason": "[mock] scripted fix"})
        if n_sim < n_patch + 1:
            purpose = "baseline" if script.mode == "same_purpose" else f"verify after patch {n_patch}"
            return "tool", ("run_testbench", {"purpose": purpose})
        last_sim = [r for r in results if r.startswith("status:")]
        if last_sim and not last_sim[-1].startswith("status: pass") and n_patch < 2:
            return "tool", ("propose_patch", {"file": fix["file"], "old": fix["old"] + " // attempt 1",
                                              "new": fix["new"], "reason": "[mock] second attempt"})
        if "ask_reviewer" in tools and "ask_reviewer" not in called and last_sim and last_sim[-1].startswith("status: pass"):
            return "tool", ("ask_reviewer", {"reason": "[mock] scripted root cause"})
        return "text", fix_report_json()

    # any other agent (e.g. probes): call the first offered tool once, then answer
    if tools and not called:
        name = next(iter(tools))
        return "tool", (name, _defaults_from_schema(tools[name].get("parameters", {})))
    return "text", "[mock] done"


def make_server(port: int, tasks_dir: Path, log_path: Path | None, mode: str = "fix"):
    script = Script(tasks_dir, mode)
    lock = threading.Lock()
    counter = {"n": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, obj: dict, code: int = 200) -> None:
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send({"object": "list", "data": [{"id": "mock-model", "object": "model"}]})

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(n) or b"{}")
            kind, payload = decide(req, script)
            with lock:
                counter["n"] += 1
                k = counter["n"]
            if kind == "tool":
                name, args = payload
                msg = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": f"call_{k}", "type": "function",
                     "function": {"name": name, "arguments": json.dumps(args)}}]}
                finish = "tool_calls"
            else:
                msg = {"role": "assistant", "content": payload}
                finish = "stop"
            if log_path:
                with lock, open(log_path, "a") as f:
                    f.write(json.dumps({"n": k, "tools": [t["function"]["name"] for t in req.get("tools", [])],
                                        "reply": {"kind": kind, "payload": payload},
                                        "request": req}) + "\n")
            self._send({"id": f"mock-{k}", "object": "chat.completion", "model": req.get("model", "mock-model"),
                        "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    return srv


def start_background(tasks_dir: Path, log_path: Path | None = None, mode: str = "fix"):
    srv = make_server(0, tasks_dir, log_path, mode)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18999)
    ap.add_argument("--tasks", default=str(Path(__file__).resolve().parents[2] / "tasks"))
    ap.add_argument("--log", default="")
    ap.add_argument("--mode", default="fix", choices=["fix", "wrong_first", "raw_json", "same_purpose"])
    a = ap.parse_args()
    s = make_server(a.port, Path(a.tasks), Path(a.log) if a.log else None, a.mode)
    print(f"mock model on http://127.0.0.1:{a.port}/v1")
    s.serve_forever()
