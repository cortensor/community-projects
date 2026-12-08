"""Scripted-brain state-machine tests (the offline model double)."""

from __future__ import annotations

import json
import unittest

from regimedesk.scripted_model import (
    FINALIZE_MARKER,
    SKEPTIC_MARKER,
    ScriptedBrain,
    compose_skeptic_note,
)

METRICS = {
    "btc_dominance_pct": 55.32,
    "eth_dominance_pct": 10.25,
    "total_market_cap_usd": 1_716_000_000_000.0,
    "market_cap_change_24h_pct": 0.07,
    "stablecoin_market_cap_usd": 264_000_000_000.0,
    "stablecoin_share_pct": 15.39,
    "total_volume_24h_usd": 91_000_000_000.0,
    "volume_change_24h_pct": 9.1,
    "last_updated": "2026-12-08T02:00:00.000Z",
}
BREADTH = {
    "sample_size": 100,
    "advancers_pct": 46.0,
    "median_change_24h_pct": -0.03,
    "top_gainers": [{"symbol": "M", "percent_change_24h": 23.5, "percent_change_7d": 1.0}],
    "top_losers": [],
}
VERDICT = {
    "regime": "Risk-Off",
    "confidence": "low",
    "votes": [
        {"signal": "btc_dominance", "value": 55.32, "unit": "%", "vote": "risk_off", "reading": "capital hiding in BTC; alts out of favour"},
        {"signal": "market_cap_change_24h", "value": 0.07, "unit": "%", "vote": "neutral", "reading": "market cap roughly flat on the day"},
        {"signal": "stablecoin_share", "value": 15.39, "unit": "%", "vote": "risk_off", "reading": "large stablecoin share: cash parked defensively"},
        {"signal": "breadth_advancers", "value": 46.0, "unit": "%", "vote": "neutral", "reading": "mixed participation across top assets"},
    ],
    "summary": "Risk-Off (low confidence).",
}
SKEPTIC_NOTE = {
    "counter_case": "Neutral-band signals could flip the vote.",
    "weakest_signal": "btc_dominance sits closest to its band edge.",
    "flip_trigger": "Breadth above 60% while dominance under 55%.",
    "skeptic_confidence": "low",
}
ALL_TOOL_SPECS = [
    {"function": {"name": name}}
    for name in (
        "fetch_global_metrics",
        "fetch_breadth",
        "classify_regime",
        "recall_briefings",
        "save_briefing",
    )
]


def tool_exchange(call_id: str, name: str, payload: dict) -> list[dict]:
    """Assistant tool_call + wrapped tool result, as OpenMinion sends them."""
    return [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": call_id, "type": "function", "function": {"name": name, "arguments": "{}"}}
            ],
        },
        {
            "role": "tool",
            "tool_call_id": call_id,
            "content": json.dumps(
                {"outputs": {"data": json.dumps(payload)}, "summary": "Tool executed successfully"}
            ),
        },
    ]


def main_payload(messages: list[dict]) -> dict:
    return {"messages": messages, "tools": ALL_TOOL_SPECS}


def called_tool(response: dict) -> str | None:
    calls = response.get("tool_calls") or []
    return calls[0]["function"]["name"] if calls else None


def submit_args(response: dict) -> dict:
    return json.loads(response["tool_calls"][0]["function"]["arguments"])


class TestInternalCalls(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = ScriptedBrain()

    def test_freshness_main_browses(self) -> None:
        payload = {
            "messages": [
                {"role": "system", "content": "You are an internal freshness-routing classifier."},
                {"role": "user", "content": "Produce today's briefing."},
            ],
            "tools": [{"function": {"name": "submit_output"}}],
        }
        args = submit_args(self.brain.respond(payload))
        self.assertEqual(args["answer_mode"], "browse_then_answer")
        self.assertTrue(args["needs_live_data"])

    def test_freshness_skeptic_direct(self) -> None:
        payload = {
            "messages": [
                {"role": "system", "content": "You are an internal freshness-routing classifier."},
                {"role": "user", "content": f'User message: "{SKEPTIC_MARKER} Challenge this draft."'},
            ],
            "tools": [{"function": {"name": "submit_output"}}],
        }
        args = submit_args(self.brain.respond(payload))
        self.assertEqual(args["answer_mode"], "direct_answer")
        self.assertFalse(args["needs_live_data"])

    def test_closure_judge_closes(self) -> None:
        payload = {
            "messages": [
                {"role": "system", "content": "[TASK HEADER] purpose: judge. Return ClosureJudgment JSON."},
                {"role": "user", "content": "Judge the completed turn."},
            ],
            "tools": [{"function": {"name": "submit_output"}}],
        }
        args = submit_args(self.brain.respond(payload))
        self.assertTrue(args["satisfied"])
        self.assertEqual(args["next_action"], "close")


class TestSkepticTurn(unittest.TestCase):
    def test_skeptic_note_from_signal_votes(self) -> None:
        draft = {
            "regime": "Risk-Off",
            "signal_votes": [
                "btc_dominance=55.32% (risk-off) — capital hiding in BTC; alts out of favour",
                "market_cap_change_24h=0.07% (neutral) — market cap roughly flat on the day",
                "stablecoin_share=15.39% (risk-off) — large stablecoin share: cash parked defensively",
                "breadth_advancers=46.0% (neutral) — mixed participation across top assets",
            ],
        }
        payload = {
            "messages": [
                {"role": "user", "content": f"{SKEPTIC_MARKER} Challenge. Evidence: {json.dumps({'draft': draft})}"}
            ],
            "tools": [{"function": {"name": "submit_output"}}],
        }
        note = submit_args(ScriptedBrain().respond(payload))
        self.assertIn("neutral band", note["counter_case"])
        self.assertIn("btc_dominance", note["weakest_signal"])


class TestComposeSkepticNote(unittest.TestCase):
    def test_dissent_branch(self) -> None:
        verdict = {
            "regime": "Risk-Off",
            "votes": [
                {"signal": "btc_dominance", "value": 45.0, "vote": "risk_on"},
                {"signal": "breadth_advancers", "value": 30.0, "vote": "risk_off"},
            ],
        }
        note = compose_skeptic_note(verdict)
        self.assertIn("dissenting", note["counter_case"])
        self.assertEqual(note["skeptic_confidence"], "medium")

    def test_unanimous_branch(self) -> None:
        verdict = {
            "regime": "Risk-On",
            "votes": [
                {"signal": "btc_dominance", "value": 45.0, "vote": "risk_on"},
                {"signal": "breadth_advancers", "value": 70.0, "vote": "risk_on"},
            ],
        }
        note = compose_skeptic_note(verdict)
        self.assertIn("agree", note["counter_case"])


class TestMainLoop(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = ScriptedBrain()
        self.base = [{"role": "user", "content": "Produce today's briefing draft."}]

    def test_first_call_fetches_metrics(self) -> None:
        response = self.brain.respond(main_payload(self.base))
        self.assertEqual(called_tool(response), "fetch_global_metrics")

    def test_then_breadth_then_classify_passthrough(self) -> None:
        messages = self.base + tool_exchange("c1", "fetch_global_metrics", METRICS)
        self.assertEqual(called_tool(self.brain.respond(main_payload(messages))), "fetch_breadth")

        messages += tool_exchange("c2", "fetch_breadth", BREADTH)
        response = self.brain.respond(main_payload(messages))
        self.assertEqual(called_tool(response), "classify_regime")
        args = json.loads(response["tool_calls"][0]["function"]["arguments"])
        self.assertEqual(json.loads(args["global_metrics_json"]), METRICS)
        self.assertEqual(json.loads(args["breadth_json"]), BREADTH)

    def test_draft_after_recall(self) -> None:
        messages = (
            self.base
            + tool_exchange("c1", "fetch_global_metrics", METRICS)
            + tool_exchange("c2", "fetch_breadth", BREADTH)
            + tool_exchange("c3", "classify_regime", VERDICT)
            + tool_exchange("c4", "recall_briefings", {"previous_briefings": []})
        )
        response = self.brain.respond(main_payload(messages))
        draft = json.loads(response["content"])
        self.assertEqual(draft["regime"], "Risk-Off")
        self.assertFalse(draft["saved"])
        self.assertEqual(draft["skeptic_summary"], "Skeptic review pending.")
        self.assertEqual(len(draft["signal_votes"]), 4)
        self.assertIn("—", draft["signal_votes"][0])

    def test_failed_fetch_retries_then_unavailable(self) -> None:
        messages = list(self.base)
        # One failed attempt: the brain retries the same step.
        messages += tool_exchange("c0", "fetch_global_metrics", {"error": "boom"})
        self.assertEqual(
            called_tool(self.brain.respond(main_payload(messages))),
            "fetch_global_metrics",
        )
        # Exhaust every step's retry budget with error payloads: the brain
        # must stop and report data unavailable instead of fabricating.
        for index in range(1, 3):
            messages += tool_exchange(f"c{index}", "fetch_global_metrics", {"error": "boom"})
        for index in range(3):
            messages += tool_exchange(f"b{index}", "fetch_breadth", {"error": "boom"})
        for index in range(3):
            messages += tool_exchange(f"r{index}", "recall_briefings", {"error": "boom"})
        response = self.brain.respond(main_payload(messages))
        briefing = json.loads(response["content"])
        self.assertIn("Data unavailable", briefing["headline"])
        self.assertFalse(briefing["saved"])


class TestFinalize(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = ScriptedBrain()
        self.finalize_user = {
            "role": "user",
            "content": f"{FINALIZE_MARKER} Skeptic note: {json.dumps(SKEPTIC_NOTE)} Incorporate it and save.",
        }
        self.evidence = (
            tool_exchange("c1", "fetch_global_metrics", METRICS)
            + tool_exchange("c2", "fetch_breadth", BREADTH)
            + tool_exchange("c3", "classify_regime", VERDICT)
            + tool_exchange("c4", "recall_briefings", {"previous_briefings": []})
        )

    def test_finalize_calls_save_with_skeptic_incorporated(self) -> None:
        response = self.brain.respond(main_payload([self.finalize_user] + self.evidence))
        self.assertEqual(called_tool(response), "save_briefing")
        args = json.loads(response["tool_calls"][0]["function"]["arguments"])
        briefing = json.loads(args["briefing_json"])
        self.assertIn("Neutral-band signals", briefing["skeptic_summary"])
        self.assertTrue(briefing["saved"])

    def test_finalize_after_save_returns_saved_true(self) -> None:
        messages = (
            [self.finalize_user]
            + self.evidence
            + tool_exchange("c5", "save_briefing", {"saved": True, "store_path": "x", "regime": "Risk-Off"})
        )
        final = json.loads(self.brain.respond(main_payload(messages))["content"])
        self.assertTrue(final["saved"])

    def test_finalize_save_denied_reports_not_persisted(self) -> None:
        messages = (
            [self.finalize_user]
            + self.evidence
            + tool_exchange("c5", "save_briefing", {"error": "denied"})
        )
        final = json.loads(self.brain.respond(main_payload(messages))["content"])
        self.assertFalse(final["saved"])
        self.assertIn("not persisted", final["what_changed"])

    def test_extract_skeptic_survives_escaped_task_envelope(self) -> None:
        # Regression: the runtime repeats the prompt JSON-escaped inside its
        # CURRENT TASK envelope, ahead of the verbatim user message. The
        # first marker occurrence does not parse; a later one does.
        escaped = json.dumps(f"{FINALIZE_MARKER} Skeptic note: {json.dumps(SKEPTIC_NOTE)} save.")
        text = f'{{"objective":{escaped}}} LATEST USER INPUT: {FINALIZE_MARKER} Skeptic note: {json.dumps(SKEPTIC_NOTE)} save.'
        note = self.brain._extract_skeptic(text)
        self.assertEqual(note["counter_case"], SKEPTIC_NOTE["counter_case"])


if __name__ == "__main__":
    unittest.main()
