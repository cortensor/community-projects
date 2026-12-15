from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


@pytest.fixture
def plan_checkpoints() -> Path:
    return EXAMPLES / "skills" / "plan-checkpoints"


@pytest.fixture
def small_plan(tmp_path: Path) -> Path:
    """Three practice requests: two the skill should handle, one it should not."""
    plan = tmp_path / "plan.yaml"
    plan.write_text(
        f"""skill: {EXAMPLES / 'skills' / 'plan-checkpoints'}
neighbors:
  - {EXAMPLES / 'skills' / 'meeting-notes'}
cases:
  - id: billing-rollout
    request: "Break the rollout of our new billing page into stages with checkpoints."
    expect: use
  - id: learn-rust
    request: "How should I learn enough Rust this weekend to build a CLI tool?"
    expect: use
  - id: standup
    request: "Summarize these standup notes: Ana fixed login; Bo is blocked on keys."
    expect: skip
""",
        encoding="utf-8",
    )
    return plan
