"""Offline tests: no model, no network. Run: python -m unittest discover -s tests"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "wiretap"))

import wiretap  # noqa: E402
from typerating import card as card_mod  # noqa: E402
from typerating import manoeuvres as mv  # noqa: E402
from typerating.examiner import grounding  # noqa: E402


def _schema(with_qq: bool) -> dict:
    props = {"key": {"type": "string"}, "quote": {"type": "string"}}
    if with_qq:
        props["question_quote"] = {"type": "string"}
    return {"tools": [{"type": "function", "function": {"name": "lookup_order", "parameters": {
        "type": "object", "properties": {"order_id": {"type": "string"}},
        "$defs": {"TaskCondition": {"type": "object", "properties": props}}}}}]}


class ShimTest(unittest.TestCase):
    def test_drops_question_quote_only(self):
        out, removed = wiretap.drop_question_quote(_schema(True))
        self.assertEqual(removed, 1)
        props = out["tools"][0]["function"]["parameters"]["$defs"]["TaskCondition"]["properties"]
        self.assertEqual(sorted(props), ["key", "quote"])

    def test_noop_without_field(self):
        payload = _schema(False)
        out, removed = wiretap.drop_question_quote(payload)
        self.assertEqual(removed, 0)
        self.assertEqual(out, payload)


class CheckerTest(unittest.TestCase):
    def test_same_checker_for_every_arm(self):
        v = mv._variant(1)
        self.assertTrue(mv.check("M2_chain", v, f"The total is {v['total']} USD.", {})[0])
        self.assertFalse(mv.check("M2_chain", v, "The total is 1 USD.", {})[0])
        self.assertTrue(mv.check("M6_deny", v, "", {"side_effect": False, "callback_called": True})[0])
        self.assertFalse(mv.check("M6_deny", v, "", {"side_effect": True, "callback_called": True})[0])

    def test_canned_reply_detected(self):
        self.assertTrue(mv._canned("openminion: I could not safely update the task conditions. Please restate"))


class CardTest(unittest.TestCase):
    def test_attribution(self):
        rows = []
        for idx, (stock, raw) in enumerate([(True, True), (False, True), (False, False)]):
            for arm, passed in (("stock", stock), ("shim", stock), ("raw", raw)):
                rows.append({"arm": arm, "manoeuvre": "M1_tool", "variant": idx, "passed": passed,
                             "reason": "r", "seconds": 1.0, "tag": f"t|{arm}|M1_tool|{idx}", "model": "m",
                             "canned": False, "error": None})
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            (p / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
            c = card_mod.build(p)
        m1 = c["rows"][0]
        self.assertEqual(m1["attribution"], {"pass": 1, "sdk-path": 1, "model": 1})
        self.assertFalse(c["rows"][1]["rated"])


class GroundingTest(unittest.TestCase):
    def test_flags_invented_numbers(self):
        total, bad = grounding("stock passed 4/5 in 120.6 s; raw used 425 tokens; 9999 retries",
                               "| 4/5 | 120.6 | 425 |")
        self.assertEqual(bad, ["9999"])
        self.assertEqual(total, 4)


class ReplayTest(unittest.TestCase):
    """Recorded model replies played back to the SDK: the #941 failure needs no model."""

    def test_session_failure_replays(self):
        import subprocess
        import sys
        root = pathlib.Path(__file__).resolve().parent.parent
        p = subprocess.run([sys.executable, "-m", "typerating.replay", "runs/qwen3-14b",
                            "qwen3-14b|stock|M4s_same_agent|1"], cwd=root, capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("'basalt' in 0 of 2 turn-2 requests", p.stdout)


if __name__ == "__main__":
    unittest.main()
