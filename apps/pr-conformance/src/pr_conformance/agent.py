"""The OpenMinion agent: deterministic check first, model judgement second."""

from __future__ import annotations

from typing import Callable, Literal

from pydantic import BaseModel, Field

from openminion.api import Agent, Handoff

from pr_conformance.tools import check_pull, check_saved_pull, list_open_pulls, save_review

ApprovalCallback = Callable[[str, dict, str], bool]

INSTRUCTIONS = """\
You review pull requests sent to the Cortensor Hackathon #5 submission repository.

Work in this order and do not skip a step:

1. Call check_pull for the pull request number you were given. If you were given
   a saved snapshot path instead, or GitHub answers with a rate limit, call
   check_saved_pull with that path. Both tools run the published checklist
   deterministically. Treat its score and gaps as facts; never
   invent a criterion it did not report.
2. Read the three note excerpts the tool returns (README, BUILDING_BLOCKS_TESTED,
   WHAT_WE_LEARNED). Judge only the part a rule cannot: is the OpenMinion SDK use
   meaningful, or is the SDK called once and then ignored?
3. Write one reviewer note of at most 40 words. Name the single most useful next
   action for the builder, in plain language. No praise padding, no list of every
   gap, no restating the checklist.

Verdict rules:
- "ready" when there is no blocking gap and the SDK use is meaningful.
- "needs_work" when the submission is real but gaps can be fixed before the deadline.
- "blocked" when the SDK is not actually used, or the PR is not a submission at all.

If a tool fails, report the failure in reviewer_note instead of guessing.

Answer format: your final answer must be one JSON object with exactly these
keys, no markdown, no code fences, no preamble:

{"pr_number": <integer>, "verdict": "ready" | "needs_work" | "blocked",
 "sdk_usage": "<one sentence>", "blocking_gaps": ["<gap>", "..."],
 "reviewer_note": "<one or two sentences>"}

The checklist score is not yours to state; the program attaches it.

The first character of the answer must be an opening brace.
"""


class ReviewVerdict(BaseModel):
    """Typed answer the agent must return."""

    pr_number: int = Field(description="Pull request number that was reviewed")
    verdict: Literal["ready", "needs_work", "blocked"]
    sdk_usage: str = Field(description="One sentence on whether OpenMinion SDK use is meaningful")
    blocking_gaps: list[str] = Field(default_factory=list, description="Gaps that must be fixed")
    reviewer_note: str = Field(description="One or two sentences addressed to the builder")


def build_agent(approval_callback: ApprovalCallback | None = None) -> Agent:
    """Create the review agent, including the feedback subagent it can hand off to."""
    feedback_writer = Agent(
        name="feedback_writer",
        instructions=(
            "You turn a reviewer verdict into one short message for the builder. "
            "Two sentences at most. Name the next action, not the whole list of gaps. "
            "Plain words, no flattery, no headings."
        ),
    )
    return Agent(
        name="pr_conformance",
        instructions=INSTRUCTIONS,
        output_type=ReviewVerdict,
        tools=[list_open_pulls, check_pull, check_saved_pull, save_review],
        handoffs=[
            Handoff(
                target=feedback_writer,
                name="draft_builder_note",
                description="Ask the feedback writer for a shorter, kinder version of the reviewer note.",
            )
        ],
    )
