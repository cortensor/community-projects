"""Assemble the report from merged classifications and actual store state."""

import json
from pathlib import Path

from .models import GeneratedWith, IssueTriage, TriageReport


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_report(
    session_id: str, classification: dict[str, IssueTriage], state: dict,
    generated_with: GeneratedWith,
) -> TriageReport:
    return TriageReport(
        schema_version="1", session_id=session_id, generated_with=generated_with,
        items=[
            item.model_copy(update={"applied_labels": state[issue_id]["labels"]})
            for issue_id, item in sorted(classification.items())
        ],
    )
