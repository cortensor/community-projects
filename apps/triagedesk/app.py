#!/usr/bin/env python3
"""TriageDesk - an OpenMinion 0.1 issue-triage agent.

One repeatable workflow: given a raw GitHub issue (title + body), the agent
must call the deterministic scoring tools, then return a typed triage verdict
a maintainer can act on: type, severity, labels, missing repro info,
possible duplicates, and a polite first reply draft.

Provider is whatever `openminion setup` configured in ./.openminion
(Groq free tier in our demo; Cortensor Portal / OpenRouter / Ollama / echo
all work through the same SDK path). Echo only checks wiring - it is NOT a
model-backed run.
"""
import argparse
import json
import os
import sys

from pydantic import BaseModel

from openminion import (Agent, AgentOutputValidationError, ProviderError,
                        TurnTimeoutError)

from triage_tools import find_similar, score_issue


class TriageVerdict(BaseModel):
    issue_type: str
    severity: str
    labels: list[str]
    missing_info: list[str]
    possible_duplicates: list[str]
    first_reply_draft: str
    summary: str


INSTRUCTIONS = (
    "You are TriageDesk, a GitHub issue triage assistant. You MUST call "
    "score_issue and find_similar before answering, and base every field on "
    "their output - never invent labels, severities, or duplicate ids. "
    "Write first_reply_draft as a short, friendly maintainer reply that asks "
    "for exactly the missing_info items (or confirms the issue is actionable "
    "when nothing important is missing). Your final answer must be ONLY a "
    "JSON object, no prose and no markdown fences, with exactly these keys: "
    "issue_type (string), severity (string), labels (list of strings), "
    "missing_info (list of strings), possible_duplicates (list of strings "
    "like '#101 title'), first_reply_draft (string), summary (string)."
)


def main() -> int:
    ap = argparse.ArgumentParser(description="Triage one GitHub issue")
    ap.add_argument("--title", required=True)
    ap.add_argument("--body", default="")
    ap.add_argument("--body-file", help="read issue body from this file")
    ap.add_argument("--session", default="triagedesk-demo",
                    help="OpenMinion session id (continuity key)")
    ap.add_argument("--model", help="explicit model override, provider:model")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--followup", action="store_true",
                    help="second turn in same session: ask what changed")
    args = ap.parse_args()

    body = args.body
    if args.body_file:
        with open(args.body_file, encoding="utf-8") as fh:
            body = fh.read()

    approvals = []

    def approval_callback(request):
        # Read-only tools should not need approval; log anything that asks.
        approvals.append(str(request)[:200])
        print(f"[approval requested] {str(request)[:200]}", file=sys.stderr)
        return False  # fail closed: TriageDesk never writes anywhere

    prompt = (f"Triage this GitHub issue.\nTitle: {args.title}\n"
              f"Body:\n{body}")
    try:
        with Agent(
            instructions=INSTRUCTIONS,
            tools=[score_issue, find_similar],
            forced_tools=["score_issue", "find_similar"],
            output_type=TriageVerdict,
            session_id=args.session,
            model=args.model,
        ) as agent:
            try:
                result = agent.run(prompt, timeout_seconds=args.timeout,
                                   approval_callback=approval_callback)
            except AgentOutputValidationError as exc:
                # Small models sometimes answer in prose despite the schema.
                # One bounded retry in the same session, quoting the failure.
                print(f"typed output invalid, retrying once: "
                      f"{exc.raw_text[:120]}", file=sys.stderr)
                result = agent.run(
                    prompt + "\nYour last answer was not valid JSON for "
                    "the schema. Call the tools again if needed, then "
                    "return ONLY a "
                    "JSON object with keys issue_type, severity, labels, "
                    "missing_info, possible_duplicates, first_reply_draft, "
                    "summary. No prose, no markdown fences.",
                    timeout_seconds=args.timeout,
                    approval_callback=approval_callback)
            verdict = result.output
            if not verdict.issue_type or not verdict.severity:
                # Schema-valid but semantically empty (observed live: the
                # retry turn lost the issue). One bounded re-ask with the
                # full issue restated; never present an empty verdict.
                print("empty verdict fields, re-asking once with issue "
                      "restated", file=sys.stderr)
                result = agent.run(
                    prompt + "\nUse the tool results. issue_type and "
                    "severity must be non-empty strings from the tools.",
                    timeout_seconds=args.timeout,
                    approval_callback=approval_callback)
                verdict = result.output
            print(json.dumps(verdict.model_dump(), indent=2))
            print(f"session={result.session_id} run_id={result.run_id} "
                  f"state={result.run_state}", file=sys.stderr)
            if args.followup:
                second = agent.run(
                    "In one sentence: what is the single most important "
                    "thing the reporter should add next?",
                    timeout_seconds=args.timeout)
                print(f"followup: {second.text}")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"typed output invalid, raw model text:\n{exc.raw_text}",
              file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
