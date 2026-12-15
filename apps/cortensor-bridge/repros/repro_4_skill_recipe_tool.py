"""Repro 4: build_recipe() silently drops unknown tool_id to None with zero warnings."""

from __future__ import annotations

import openminion
from openminion.modules.skill.runtime.parser import build_recipe


def main() -> None:
    print(f"openminion={openminion.__version__}")
    recipe, warnings = build_recipe(
        front_matter={
            "recipe": {
                "objective": "Run Cortensor cutover audit",
                "steps": [
                    {
                        "step_id": "probe",
                        "instruction": "Probe the target endpoint",
                        "tool_id": "plugin.cortensor_bridge.nonexistent_tool",
                    }
                ],
            }
        },
        skill_name="cortensor-cutover",
        risk_class="low",
        known_tools=["plugin.cortensor_bridge.probe_endpoint"],
    )
    print("4 recipe.steps[0].tool_id =", repr(recipe.steps[0].tool_id if recipe else None))
    print("4 warnings =", repr(warnings))


if __name__ == "__main__":
    main()
