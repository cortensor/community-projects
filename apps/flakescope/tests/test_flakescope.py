"""Offline tests: no model calls. Run with python -m unittest discover -s tests."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from flakescope import capture, catalog, probe
from flakescope.report import render

VERDICT = {"satisfied": True, "reason": "done", "next_action": "close", "final_answer": "ready"}


def _db(root: Path, events: list[tuple[str, dict]]) -> None:
    (root / "telemetry").mkdir(parents=True)
    db = sqlite3.connect(root / "telemetry" / "telemetry.db")
    db.execute("create table events (id integer primary key, event_type text, data text)")
    db.executemany(
        "insert into events (event_type, data) values (?, ?)",
        [(kind, json.dumps(data)) for kind, data in events],
    )
    db.commit()
    db.close()


class CaptureTests(unittest.TestCase):
    def test_overlong_critique_is_reported_by_field_without_content(self):
        critique = {"intent_id": "i", "summary": "s", "next_time_action": "x" * 154}
        [fact] = capture.facts_for("submit_output", {**VERDICT, "post_completion_critique": critique})
        self.assertFalse(fact["valid"])
        self.assertEqual(
            fact["errors"],
            [{"loc": "post_completion_critique.next_time_action", "type": "string_too_long", "length": 154}],
        )
        self.assertNotIn("x" * 10, json.dumps(fact))

    def test_question_quote_on_a_new_task_is_flagged(self):
        update = {
            "operation": "start", "expected_revision": 0, "user_quote": "Check order A-104",
            "objective": "Check order", "set_conditions": [
                {"key": "order.id", "quote": "A-104", "question_quote": "Check order A-104"}
            ],
        }
        [fact] = capture.facts_for("lookup_order", {"order_id": "A-104", "task_update": update})
        self.assertTrue(fact["valid"] and fact["question_quote"])
        self.assertEqual(fact["operation"], "start")

    def test_tool_call_returned_as_json_text_is_read(self):
        body = {"choices": [{"message": {"content": json.dumps(
            {"tool_calls": [{"name": "submit_output", "arguments": VERDICT}]})}}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            capture.record_response(body, str(path))
            [line] = path.read_text().splitlines()
        self.assertEqual(json.loads(line)["kind"], "closure_judgment")


class ProbeTests(unittest.TestCase):
    def test_telemetry_counts_warnings_with_ids_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _db(root, [
                ("brain.closure_gate.started", {}),
                ("context.manifest.validation_failed", {
                    "status": "warning",
                    "reason": "llm.call.started not found for 6c77ea6d-4686-4a97-8a87-9cd766e9acfc"}),
                ("brain.closure_gate.completed", {"status": "ok"}),
            ])
            events = probe.telemetry_events(root)
        self.assertEqual(events, {
            "brain.closure_gate.started": 1,
            "context.manifest.validation_failed|llm.call.started not found for <id>": 1,
        })

    def test_symptoms_join_reply_telemetry_and_facts(self):
        trial = probe.Trial(
            index=3, exit_code=0, seconds=20.0,
            reply="[act] closure judgment unavailable; turn marked unverified and stopped.",
            events={"brain.closure_gate.started": 1, "brain.closure_gate.failed": 1,
                    "context.manifest.validation_failed|llm.call.started not found for <id>": 1},
            facts=[{"kind": "closure_judgment", "valid": False, "errors": [
                {"loc": "post_completion_critique.lessons.0", "type": "string_too_long", "length": 131}]}],
        )
        self.assertEqual(probe.symptoms_for(trial), [
            "closure_call_untracked",
            "closure_gate_failed",
            "closure_output_invalid:post_completion_critique.lessons.*:string_too_long",
            "turn_unverified",
        ])

    def test_summary_separates_visible_failures_from_internal_symptoms(self):
        trials = [
            probe.Trial(1, 0, 10.0, "ready", ["closure_call_untracked"]),
            probe.Trial(2, 0, 30.0, "unverified", ["closure_call_untracked", "turn_unverified"]),
            probe.Trial(3, 0, 20.0, "ready", []),
        ]
        summary = probe.summarize(trials)
        self.assertEqual(summary["user_visible_failures"], 1)
        self.assertEqual(summary["failed_runs"], [2])
        self.assertEqual(summary["runs_with_internal_symptoms"], 2)
        self.assertEqual(summary["clusters"]["closure_call_untracked"], {"count": 2, "runs": [1, 2]})
        self.assertEqual(summary["median_seconds"], 20.0)

    def test_leaked_signal_markup_is_a_visible_failure(self):
        reply = "Order A-104 is ready.\n\n<confident_complete>\nready\n</confident_complete>"
        trial = probe.Trial(1, 0, 9.0, reply)
        trial.symptoms = probe.symptoms_for(trial)
        self.assertEqual(trial.symptoms, ["signal_markup_leak"])
        self.assertEqual(probe.summarize([trial])["user_visible_failures"], 1)
        self.assertTrue(catalog.lookup("signal_markup_leak")["issue"].endswith("/928"))


class CatalogAndReportTests(unittest.TestCase):
    def test_field_specific_symptom_maps_to_its_issue(self):
        entry = catalog.lookup("closure_output_invalid:post_completion_critique.next_time_action:string_too_long")
        self.assertTrue(entry["issue"].endswith("/925"))
        self.assertEqual(catalog.lookup("something_new")["issue"], "")

    def test_report_takes_run_numbers_from_probe_data(self):
        trials = [probe.Trial(1, 0, 10.0, "ok | done", ["closure_call_untracked"])]
        text = render("order_agent.py", probe.summarize(trials), trials, None,
                      "deterministic probe only (--no-agent)", catalog.lookup)
        self.assertIn("| `closure_call_untracked` | 1/1 [1] | [926](", text)
        self.assertIn("ok / done", text)


if __name__ == "__main__":
    unittest.main()
