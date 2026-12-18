"""Recheck captured --details JSON locally. No GitHub or provider requests."""
import argparse
import json
from pathlib import Path

from agent import TriageReport, _extract_json_verdict, competition_rules, completed_turn


ROOT = Path(__file__).resolve().parent / "examples"


def read_evidence(path):
    """Identify a damaged capture without printing the payload or local home path."""
    name = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path.name
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {name} at line {exc.lineno}, column {exc.colno}. "
            "Restore the original file and retry."
        ) from None
    except UnicodeDecodeError:
        raise ValueError(
            f"Invalid UTF-8 in {name}. Restore the original file and retry."
        ) from None


def replay(data):
    issue, runtime = data["issue"], data["runtime"]
    if issue["state"] not in ("open", "closed") or not isinstance(
        issue["assignees"], list
    ):
        raise ValueError("Invalid snapshot")
    if (
        any(
            type(issue[k]) is not int or issue[k] < 0
            for k in ("comments", "attempt_claim_count")
        )
        or issue["attempt_claim_count"] > issue["comments"]
    ):
        raise ValueError("Invalid counts")
    turns = runtime["turns"]
    if type(runtime["attempts"]) is not int or not isinstance(turns, list):
        raise ValueError("Invalid turn trace")
    if not turns or runtime["attempts"] != len(turns):
        raise ValueError("Inconsistent turn count")
    final = turns[-1]
    if not completed_turn(final):
        raise ValueError("Missing completed SDK run")
    if data["verdict_source"] != "LLM (Parsed JSON)":
        raise ValueError("Rule fallback cannot serve as model evidence")
    report, _ = _extract_json_verdict(data["raw_llm_reply"])
    if not report or report != TriageReport.model_validate(data["report"]):
        raise ValueError("Recorded report does not match the assistant reply")
    if type(issue["issue_number"]) is not int:
        raise ValueError("Expected an integer issue number")
    if (report.repo.casefold(), report.issue_number) != (issue["repo"].casefold(), issue["issue_number"]):
        raise ValueError("Report describes another issue")
    expected = competition_rules(
        issue["state"], issue["comments"], issue["attempt_claim_count"], bool(issue["assignees"])
    )
    if (report.competition_level, report.verdict) != expected:
        raise ValueError(f"Report conflicts with rules {expected}")
    checks = data["verification"]
    if any(type(checks[k]) is not int for k in ("rule_comments", "rule_competition_signals")):
        raise ValueError("Invalid rule counts")
    if checks["status"] != "verified" or checks["rule_consistent"] is not True or (
        checks["expected_competition"], checks["expected_verdict"]
    ) != expected or (
        checks["rule_state"], checks["rule_comments"], checks["rule_competition_signals"]
    ) != (issue["state"], issue["comments"], issue["attempt_claim_count"]):
        raise ValueError("Stored rule comparison disagrees with snapshot")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    for path in parser.parse_args(argv).files or [ROOT / f"issue-{n}.json" for n in (1218, 1236, 327)]:
        try:
            data = read_evidence(path)
        except OSError:
            parser.error(f"Cannot read {path.name}. Supply a readable capture file.")
        except ValueError as exc:
            parser.error(str(exc))
        if isinstance(data, dict) and "queue" in data and "issue" not in data:
            parser.error(f"{path.name} is a queue summary. Replay the original issue files from --save.")
        try:
            result = replay(data)
        except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError):
            parser.error(f"Cannot verify {path.name}. Use an original --details capture with a verified model reply.")
        print(f"REPLAY {result.repo} #{result.issue_number}: {result.verdict} "
              f"({result.competition_level}), run {data['runtime']['turns'][-1]['run_id']}")


if __name__ == "__main__":
    main()
