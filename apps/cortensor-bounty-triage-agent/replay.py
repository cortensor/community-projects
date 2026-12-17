"""Recheck captured --details JSON locally. No GitHub or provider requests."""
import argparse
import json
from pathlib import Path

from agent import _extract_json_verdict, competition_rules


def replay(data):
    issue, runtime = data["issue"], data["runtime"]
    turns = runtime["turns"]
    if not turns or runtime["attempts"] != len(turns):
        raise ValueError("Inconsistent turn count")
    final = turns[-1]
    if final["run_state"] != "completed" or not final["run_id"]:
        raise ValueError("Missing completed SDK run")
    if data["verdict_source"] != "LLM (Parsed JSON)":
        raise ValueError("Rule fallback cannot serve as model evidence")
    report, _ = _extract_json_verdict(data["raw_llm_reply"])
    if not report or report.model_dump() != data["report"]:
        raise ValueError("Recorded report does not match the assistant reply")
    if (report.repo.casefold(), report.issue_number) != (issue["repo"].casefold(), issue["issue_number"]):
        raise ValueError("Report describes another issue")
    expected = competition_rules(
        issue["state"], issue["comments"], issue["attempt_claim_count"], bool(issue["assignees"])
    )
    if (report.competition_level, report.verdict) != expected:
        raise ValueError(f"Report conflicts with rules {expected}")
    checks = data["verification"]
    if checks["status"] != "verified" or checks["rule_consistent"] is not True or (
        checks["expected_competition"], checks["expected_verdict"]
    ) != expected or (
        checks["rule_state"], checks["rule_comments"], checks["rule_competition_signals"]
    ) != (issue["state"], issue["comments"], issue["attempt_claim_count"]):
        raise ValueError("Stored rule comparison disagrees with snapshot")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    root = Path(__file__).parent / "examples"
    for path in parser.parse_args().files or [root / f"issue-{n}.json" for n in (1218, 1236, 327)]:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        result = replay(data)
        print(f"REPLAY {result.repo} #{result.issue_number}: {result.verdict} "
              f"({result.competition_level}), run {data['runtime']['turns'][-1]['run_id']}")
