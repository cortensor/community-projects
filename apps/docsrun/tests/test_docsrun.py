"""Unit tests that need no network and no model: python -m unittest discover -s tests"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docsrun.extract import Item, extract_page  # noqa: E402
from docsrun.investigate import item_prompt, parse_verdict  # noqa: E402
from docsrun.pacer import Pacer, _purpose  # noqa: E402
from docsrun.publish import publish  # noqa: E402
from docsrun.triage import triage  # noqa: E402

PAGE = """# Guide

Set it up:

```bash
export OPENMINION_HOME=/tmp/x
pip install openminion
$ openminion setup --provider openai \\
    --model gpt-4.1-mini   # pick any model
openminion run TASK_ID
```

```python
from openminion import Agent
print(Agent)
```
"""


def item(code: str, kind: str = "python") -> Item:
    return Item(id="x", page="p.md", line=1, kind=kind, code=code)


class Extract(unittest.TestCase):
    def test_page(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "g.md").write_text(PAGE)
            items = extract_page(Path(d), "g.md")
        self.assertEqual([i.kind for i in items], ["shell", "shell", "python"])
        setup = items[0]
        self.assertEqual(setup.code, "openminion setup --provider openai --model gpt-4.1-mini")
        self.assertEqual(setup.preamble, ["export OPENMINION_HOME=/tmp/x"])
        self.assertEqual(setup.heading, "Guide")
        self.assertNotIn("pip install", " ".join(i.code for i in items))


class Triage(unittest.TestCase):
    def test_fragment_needs_unbound_name(self):
        out = "NameError: name 'agent' is not defined"
        self.assertEqual(triage(item("result = agent.run('x')"), {"output": out})["category"], "fragment")
        self.assertIsNone(triage(item("agent = make()\nprint(foo)"), {"output": out}))

    def test_placeholder_and_service(self):
        self.assertEqual(triage(item("openminion run TASK_ID", "shell"), {"output": "error"})["category"], "placeholder")
        self.assertEqual(triage(item("openminion x", "shell"), {"output": "Missing credential OPENAI_API_KEY"})["category"],
                         "needs_service")

    def test_server_timeout(self):
        v = triage(item("openminion graph serve", "shell"), {"output": "Serving graph at http://127.0.0.1:8000", "timed_out": True})
        self.assertEqual(v["by"], "rule:server")

    def test_unknown_goes_to_agent(self):
        self.assertIsNone(triage(item("openminion foo", "shell"), {"output": "No such command 'foo'."}))


class Verdicts(unittest.TestCase):
    def test_lenient_parse(self):
        v = parse_verdict('Final answer: {"category": "doc_bug", "reason": "flag renamed", "fix": "openminion x --y"}')
        self.assertEqual((v.category, v.explanation, v.fixed_code), ("doc_bug", "flag renamed", "openminion x --y"))
        self.assertIsNone(parse_verdict('{"category": "made_up"}'))
        self.assertIsNone(parse_verdict("no json here"))

    def test_prompt_has_history_and_files(self):
        p = item_prompt(item("openminion", "shell"), {"exit_code": 2, "seconds": 0.4, "output": "not found"},
                        history=[(item("openminion config init", "shell"), {"ok": True})], changed=["./.openminion/agents.json (new)"])
        self.assertIn("openminion config init -> ok", p)
        self.assertIn("./.openminion/agents.json (new)", p)


class PacerKey(unittest.TestCase):
    def test_injects_real_key_and_logs(self):
        seen = {}

        class Up(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                seen["auth"] = self.headers.get("authorization")
                self.rfile.read(int(self.headers.get("content-length", 0)))
                out = json.dumps({"usage": {"prompt_tokens": 3, "completion_tokens": 1}}).encode()
                self.send_response(200)
                self.send_header("x-request-id", "req_test")
                self.send_header("content-length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        up = HTTPServer(("127.0.0.1", 0), Up)
        threading.Thread(target=up.serve_forever, daemon=True).start()
        p = Pacer(f"http://127.0.0.1:{up.server_address[1]}/v1", api_key="real-key")
        base = p.start()
        try:
            req = urllib.request.Request(base + "/chat/completions", data=b'{"model":"m","messages":[]}',
                                         headers={"Authorization": "Bearer dummy", "content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.headers.get("x-request-id"), "req_test")
        finally:
            p.stop()
            up.shutdown()
            up.server_close()
        self.assertEqual(seen["auth"], "Bearer real-key")
        self.assertEqual(p.calls[0]["tokens"], [3, 1])

    def test_purpose(self):
        self.assertEqual(_purpose({"messages": [{"role": "system", "content": "... include exactly one task_update ..."}]}), "entry")


class Publish(unittest.TestCase):
    def test_numbers_come_from_records(self):
        recs = [
            {"type": "item", "id": "a", "page": "p", "line": 1, "kind": "shell", "code": "openminion ok", "run": {"ok": True}},
            {"type": "item", "id": "b", "page": "p", "line": 2, "kind": "shell", "code": "openminion bad", "run": {"ok": False},
             "verdict": {"category": "doc_bug", "by": "agent"},
             "agent": {"verdict": {"category": "doc_bug", "fixed_code": "openminion good"}, "fix_check": {"ok": True},
                       "trace": [{"event": "approval", "approved": True}], "model_calls": [{"purpose": "entry"}], "seconds": 5},
             "oneshot": {"verdict": {"category": "doc_bug", "fixed_code": "openminion nope"}, "fix_check": {"ok": False}}},
        ]
        with tempfile.TemporaryDirectory() as d:
            rv = Path(d) / "r.json"
            rv.write_text(json.dumps({"records": recs, "model_calls": [], "agent_model": "m"}))
            n = publish(rv, None, Path(d) / "out")
            self.assertTrue((Path(d) / "out" / "items" / "b.json").exists())
        self.assertEqual((n["examples"], n["ran_as_written"], n["by_category"]), (2, 1, {"doc_bug": 1}))
        self.assertEqual((n["agent"]["fixes_verified"], n["oneshot"]["fixes_verified"]), (1, 0))
        self.assertEqual(n["agent"]["approvals_granted"], 1)


class PreambleTest(unittest.TestCase):
    def test_state_lines(self):
        from docsrun.extract import _is_state
        for line in ("cd openminion", "export A=1 B=2", 'ROOT="$(git rev-parse --show-toplevel)"', 'X="a b"'):
            self.assertTrue(_is_state(line), line)
        for line in ("PYTHONPATH=src \"$PY\" - <<'PY'", "A=1 openminion tasks list", "openminion setup"):
            self.assertFalse(_is_state(line), line)

    def test_env_prefixed_command_is_an_item(self):
        from docsrun.extract import extract_page
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "p.md").write_text("```bash\nexport K=1\nOPENMINION_AGENT_ID=a openminion tasks list\n```\n")
            items = extract_page(Path(d), "p.md")
        self.assertEqual([(i.code, i.preamble) for i in items], [("OPENMINION_AGENT_ID=a openminion tasks list", ["export K=1"])])


class SetupStateTest(unittest.TestCase):
    def test_setup_runs_once_and_keeps_variables(self):
        import shutil, sys
        from docsrun.sandbox import PageSandbox
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "f.txt").write_text("x")
            sb = PageSandbox(Path(d), Path(sys.executable).parent, None)
            try:
                pre = ['h="$(mktemp -d)"', 'cp f.txt "$h/"']
                a = sb.run_shell('ls "$h"', preamble=pre)
                b = sb.run_shell('echo "$h"; ls "$h"', preamble=pre + ["export K=1"])
                c = sb.run_shell("echo k=$K", preamble=None)
            finally:
                sb.close()
        self.assertEqual(a.output.strip(), "f.txt")
        self.assertEqual(b.output.split()[1], "f.txt")
        self.assertEqual(len(sb.setup_log), 3)  # each line ran once
        self.assertEqual(c.output.strip(), "k=1")


class CategoryTest(unittest.TestCase):
    def test_near_miss_categories(self):
        from docsrun.investigate import parse_verdict
        v = parse_verdict('openminion: {"category": "example/model-output mismatch", "explanation": "x"}')
        self.assertEqual(v.category, "model_output")
        self.assertEqual(parse_verdict('{"category": "Doc bug", "explanation": "x"}').category, "doc_bug")
        self.assertIsNone(parse_verdict('{"category": "weird", "explanation": "x"}'))


class ErrorLineTest(unittest.TestCase):
    def test_last_error_line(self):
        from docsrun.investigate import last_error_line
        out = "Traceback (most recent call last):\n  File x\nRuntimeError: no loop\n\nINFO ok\nProviderError: HTTP 400: bad name\n"
        self.assertEqual(last_error_line(out), "ProviderError: HTTP 400: bad name")
        self.assertEqual(last_error_line("all good"), "")



class RunsExampleTest(unittest.TestCase):
    def test_shell_fix_must_run_the_command(self):
        from docsrun.investigate import runs_example
        self.assertTrue(runs_example("shell", "openminion --agent default chat", "openminion --agent openminion chat"))
        self.assertFalse(runs_example("shell", "openminion run hello", "openminion config init"))

    def test_python_fix_keeps_most_calls(self):
        from docsrun.investigate import runs_example
        code = "a = Agent(x)\nr = a.run('hi')\nprint(r.text)"
        self.assertTrue(runs_example("python", code, "a = Agent(y)\nr = a.run('hi')"))
        self.assertFalse(runs_example("python", code, "import os\nos.makedirs('x')"))


class FixRuleTest(unittest.TestCase):
    def test_fix_kept_only_for_doc_bug(self):
        from docsrun.investigate import keep_fix_for_doc_bug
        v = keep_fix_for_doc_bug({"category": "depends_on_earlier", "explanation": "", "evidence": "", "fixed_code": "x"})
        self.assertEqual(v["fixed_code"], "")
        self.assertEqual(v["set_aside_fix"], "x")
        self.assertEqual(keep_fix_for_doc_bug({"category": "doc_bug", "fixed_code": "y"})["fixed_code"], "y")


class TtyRuleTest(unittest.TestCase):
    def test_usage_only_then_waits_in_terminal(self):
        from docsrun.extract import Item
        from docsrun.triage import needs_tty_check, triage
        it = Item(id="t", page="p.md", line=1, kind="shell", code='openminion --dir "$PWD"', heading="", context="", preamble=[])
        run = {"ok": False, "exit_code": 1, "output": "usage: openminion [-h]\n..."}
        self.assertTrue(needs_tty_check(it, run))
        run["tty_run"] = {"timed_out": True, "exit_code": None, "output": "OpenMinion\n> "}
        v = triage(it, run)
        self.assertEqual((v["category"], v["by"]), ("needs_terminal", "rule:tty"))
        run["tty_run"] = {"timed_out": False, "exit_code": 2, "output": "error"}
        self.assertIsNone(triage(it, run))


class OwnFileRuleTest(unittest.TestCase):
    def test_reader_file_is_placeholder(self):
        from docsrun.extract import Item
        from docsrun.triage import triage
        it = Item(id="t", page="p.md", line=1, kind="shell", code='openminion run --image ./screenshot.png "Explain"')
        out = "openminion: internal error: FileNotFoundError: [Errno 2] No such file or directory: 'screenshot.png'"
        self.assertEqual(triage(it, {"ok": False, "exit_code": 1, "output": out})["by"], "rule:own_file")
        it2 = Item(id="u", page="p.md", line=1, kind="shell", code="python ./examples/sdk/x.py")
        self.assertIsNone(triage(it2, {"ok": False, "exit_code": 2, "output": "can't open file: No such file or directory: 'examples/sdk/x.py'"}))

if __name__ == "__main__":
    unittest.main()
