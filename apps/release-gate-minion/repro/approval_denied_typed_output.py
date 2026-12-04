"""Minimal reproduction of OpenMinion 0.1.25 rough edge:
When Agent(..., output_type=BaseModel) invokes a WRITE_SAFE tool and
approval_callback returns False, OpenMinion short-circuits the turn with a
plain-text confirmation-declined message ("<agent>: Confirmation declined..."),
which then fails Pydantic JSON coercion with AgentOutputValidationError instead
of feeding the denial back to the model or raising a dedicated ApprovalDeniedError.
"""

from __future__ import annotations

import json
from pathlib import Path
from pydantic import BaseModel

import openminion
from openminion import Agent, AgentOutputValidationError, tool


class TinyVerdict(BaseModel):
    ok: bool
    note: str


@tool(name="demo_write_action", min_scope="WRITE_SAFE", idempotent=False)
def demo_write_action(note: str) -> dict[str, str]:
    """Write-gated tool that requires approval_callback confirmation."""
    return {"written": note}


def main() -> None:
    cfg = Path(__file__).resolve().parent.parent / "configs" / "ollama.json"
    denied_calls: list[str] = []

    def deny_all(tool_name: str, args: dict, approval_id: str) -> bool:
        denied_calls.append(f"{tool_name}({approval_id})")
        return False

    agent: Agent[str, TinyVerdict] = Agent(
        name="repro_typed_deny",
        agent_id="release_gate",
        config_path=str(cfg),
        instructions='Call demo_write_action(note="test"). Then reply ONLY with JSON {"ok": true, "note": "done"}.',
        output_type=TinyVerdict,
        tools=[demo_write_action],
    )
    try:
        res = agent.run("Run demo_write_action now.", approval_callback=deny_all, timeout_seconds=60)
        print(json.dumps({"status": "unexpected_success", "output": res.output.model_dump()}, indent=2))
    except AgentOutputValidationError as exc:
        print(
            json.dumps(
                {
                    "openminion_version": openminion.__version__,
                    "reproduced": True,
                    "exception": type(exc).__name__,
                    "denied_calls": denied_calls,
                    "raw_text": exc.raw_text,
                    "summary": "Declining approval_callback on a typed Agent returns plain-text denial body that crashes Pydantic output_type validation.",
                },
                indent=2,
            )
        )
    finally:
        agent.close()


if __name__ == "__main__":
    main()
