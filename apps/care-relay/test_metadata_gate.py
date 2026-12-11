import unittest
from types import SimpleNamespace

from care_relay import evaluate_result


def result(run_state="completed", metadata=None):
    return SimpleNamespace(run_state=run_state, metadata=metadata or {})


CALLS = [("wednesday", {"transport": "Alex", "escort": "Morgan", "shopping": "Jamie"})]
OK_METADATA = {"tool_execution_count": "1", "tool_verified": "true"}


class EvaluateResultTests(unittest.TestCase):
    def test_completed_verified_run_is_accepted(self):
        plan, outcome = evaluate_result(result(metadata=OK_METADATA), CALLS)
        self.assertEqual(outcome, "ok")
        self.assertEqual(plan, CALLS[-1])

    def test_completed_without_tool_execution_is_rejected(self):
        # llama.cpp b8200 rough edge: turn completes, the app tool never runs.
        plan, outcome = evaluate_result(
            result(metadata={"tool_execution_count": "0", "tool_verified": "false"}), []
        )
        self.assertIsNone(plan)
        self.assertEqual(outcome, "completed-without-tool")

    def test_unverified_execution_is_rejected(self):
        plan, _ = evaluate_result(
            result(metadata={"tool_execution_count": "1", "tool_verified": "false"}), CALLS
        )
        self.assertIsNone(plan)

    def test_failed_run_state_is_rejected(self):
        plan, outcome = evaluate_result(result(run_state="failed", metadata=OK_METADATA), CALLS)
        self.assertIsNone(plan)
        self.assertEqual(outcome, "run_state=failed")

    def test_ambiguous_lookups_are_rejected(self):
        calls = [
            ("wednesday", {"transport": "Alex"}),
            ("wednesday", {"transport": "Morgan"}),
        ]
        plan, outcome = evaluate_result(result(metadata=OK_METADATA), calls)
        self.assertIsNone(plan)
        self.assertEqual(outcome, "completed-without-tool")


if __name__ == "__main__":
    unittest.main()


class DirtyMetadataTests(unittest.TestCase):
    """Regression: dirty metadata must reject the proposal, never crash."""

    def test_non_numeric_execution_count_is_rejected(self):
        plan, outcome = evaluate_result(
            result(metadata={"tool_execution_count": "1,0", "tool_verified": "true"}), CALLS
        )
        self.assertIsNone(plan)
        self.assertEqual(outcome, "completed-without-tool")

    def test_none_execution_count_is_rejected(self):
        plan, _ = evaluate_result(
            result(metadata={"tool_execution_count": None, "tool_verified": "true"}), CALLS
        )
        self.assertIsNone(plan)

    def test_whitespace_padded_count_parses(self):
        plan, outcome = evaluate_result(
            result(metadata={"tool_execution_count": " 1 ", "tool_verified": "true"}), CALLS
        )
        self.assertEqual(outcome, "ok")
        self.assertEqual(plan, CALLS[-1])

    def test_metadata_closure_mismatch_is_rejected(self):
        # Two identical closure records but metadata says one execution.
        calls = [CALLS[0], CALLS[0]]
        plan, outcome = evaluate_result(result(metadata=OK_METADATA), calls)
        self.assertIsNone(plan)
        self.assertEqual(outcome, "completed-without-tool")
