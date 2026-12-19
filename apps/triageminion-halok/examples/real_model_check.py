"""Reproduction script for finding K2 — kept as evidence, not the product path.

Configure OpenMinion first, for example:

    ollama pull qwen2.5:3b-instruct
    openminion setup --provider ollama --model qwen2.5:3b-instruct --no-chat
    python examples/real_model_check.py

This script deliberately uses ``Agent(output_type=TriageDecision)`` exactly
as the SDK documents it.  On the Ollama preset it is *expected to fail*
with ``AgentOutputValidationError`` after several minutes: the runtime
returns prose instead of the schema (finding K2 in
``findings/findings.md``; measurements in ``logs/phase1-real-model.md``).
The production classifier (``triageminion.classifier``) therefore treats
the model as a text engine and validates locally.  This script prints
timing and run metadata so the result can be distinguished from the echo
provider.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from openminion import Agent, AgentOutputValidationError, ProviderError  # noqa: E402
from triageminion.models import IssueRecord, TriageDecision  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-id", default=None)
    parser.add_argument("--config", default=None)
    args = parser.parse_args()

    issue = IssueRecord(
        issue_id="LIVE-CHECK-001",
        title="Password reset returns HTTP 500",
        body=(
            "After requesting a password reset, opening the reset link shows "
            "a server error and users cannot sign in."
        ),
        reporter="synthetic-live-check",
    )

    started = time.perf_counter()
    try:
        with Agent(
            agent_id=args.agent_id,
            config_path=args.config,
            instructions=(
                "You are TriageMinion. Classify the synthetic issue using "
                "the exact supplied schema. Do not invent a duplicate."
            ),
            output_type=TriageDecision,
            session_id="triageminion-live-check",
        ) as agent:
            result = agent.run(
                "Triage this issue:\n"
                + json.dumps(issue.model_dump(mode="json"), indent=2),
                # CPU-only local inference can be slow; allow a bounded but
                # generous turn so slowness is measured, not masked.
                timeout_seconds=900,
            )
    except AgentOutputValidationError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "AgentOutputValidationError",
                    "raw_text": exc.raw_text,
                    "elapsed_seconds": round(time.perf_counter() - started, 3),
                },
                indent=2,
            )
        )
        return 2
    except ProviderError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "ProviderError",
                    "code": exc.code,
                    "message": exc.message,
                    "elapsed_seconds": round(time.perf_counter() - started, 3),
                },
                indent=2,
            )
        )
        return 1

    elapsed = time.perf_counter() - started
    print(
        json.dumps(
            {
                "ok": True,
                "elapsed_seconds": round(elapsed, 3),
                "session_id": result.session_id,
                "run_id": result.run_id,
                "run_state": result.run_state,
                "stats": result.stats,
                "output": result.output.model_dump(mode="json"),
                "text": result.text,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
