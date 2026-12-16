"""Reproduce openminion/openminion#1218 with the application schema, offline."""
import json
from importlib.metadata import version

from openminion import Agent
from openminion.api.agent import AgentOutputValidationError
from pydantic import ValidationError

from agent import TriageReport, _extract_json_verdict


class FixedReply:
    def __init__(self, body: str):
        self.body = body

    def run_turn(self, **kwargs):
        return {"body": self.body}


def main():
    print("OpenMinion", version("openminion"), "Pydantic", version("pydantic"))
    first = dict(repo="demo/repo", issue_number=274, verdict="SKIP",
                 competition_level="HIGH", summary="Contested")
    second = dict(repo="demo/repo", issue_number=541, verdict="GO",
                  competition_level="LOW", summary="Uncontested")
    observed = 0
    for method in ("run", "run_stream"):
        for rows in (second, [second], [first, second], [second, first], [first, {}], []):
            raw = json.dumps(rows)
            try:
                expected = TriageReport.model_validate_json(raw)
            except ValidationError:
                expected = None
            for shape in (rows, raw):
                report, _ = _extract_json_verdict({"body": shape})
                assert report == expected, (method, shape)
            sdk = Agent(runtime=FixedReply(raw), output_type=TriageReport)
            try:
                result = getattr(sdk, method)("Triage issue 541")
                assert result.text == raw
                actual = result.output
            except AgentOutputValidationError as error:
                assert error.raw_text == raw
                actual = None
            if actual != expected:
                observed += 1
                assert isinstance(rows, list) and actual is not None
                print(method, [r.get("issue_number") for r in rows],
                      "SDK selected", actual.issue_number, actual.verdict, "| host rejected batch")
    print("Unexpected SDK selections:", observed, "of 12 cases")
    print("Host matched single-report validation for all controls and arrays.")


if __name__ == "__main__":
    main()
