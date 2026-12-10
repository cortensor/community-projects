from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .agent import TriageRun, sdk_version
from .models import Issue
from .observations import ObservationLog

RECEIPT_VERSION = 1
RECEIPT_DIRNAME = "runs"


def receipt_filename(issue_id: str, moment: datetime) -> str:
    stamp = moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{issue_id}-{stamp}.json"


def default_receipt_path(reports_dir: str | Path, issue_id: str, moment: datetime) -> Path:
    return Path(reports_dir) / RECEIPT_DIRNAME / receipt_filename(issue_id, moment)


def build_receipt(
    run: TriageRun,
    issue: Issue,
    *,
    mode: str,
    config_path: str | Path,
    command: str,
    moment: datetime,
) -> dict[str, Any]:
    log = ObservationLog()
    for observation in run.observations:
        log.record(
            observation.tool,
            observation.arguments,
            observation.facts,
            observation.result_excerpt,
        )
    claims = _claims(run)
    links = log.link_claims(claims)
    decision = run.decision.model_dump(mode="json") if run.decision else None
    return {
        "receipt_version": RECEIPT_VERSION,
        "generated_at": moment.astimezone(UTC).isoformat(),
        "command": command,
        "mode": mode,
        "provider": run.provider,
        "model": run.model,
        "config_path": str(config_path),
        "issue": issue.model_dump(mode="json"),
        "decision": decision,
        "decision_markdown": run.decision.to_markdown() if run.decision else "",
        "claims": claims,
        "evidence_links": [link.to_dict() for link in links],
        "tool_observations": [observation.to_dict() for observation in run.observations],
        "sdk": {
            "version": sdk_version(),
            "session_id": run.session_id,
            "run_id": run.run_id,
            "run_state": run.run_state,
            "stats": run.stats,
            "metadata": run.metadata,
            "registered_tools": run.tools,
            "structured": run.structured,
        },
        "error": run.error,
        "error_kind": run.error_kind,
        "error_class": run.error_class,
    }


def relink_receipt(payload: dict[str, Any]) -> dict[str, Any]:
    log = ObservationLog()
    observations = payload.get("tool_observations", [])
    for observation in observations if isinstance(observations, list) else []:
        if not isinstance(observation, dict):
            continue
        log.record(
            str(observation.get("tool", "")),
            dict(observation.get("arguments") or {}),
            dict(observation.get("facts") or {}),
            str(observation.get("result_excerpt", "")),
        )
    claims = payload.get("claims", [])
    claim_list = [str(claim) for claim in claims] if isinstance(claims, list) else []
    relinked = dict(payload)
    relinked["evidence_links"] = [link.to_dict() for link in log.link_claims(claim_list)]
    relinked["evidence_links_relinked"] = True
    return relinked


def _claims(run: TriageRun) -> list[str]:
    if run.decision is None:
        return []
    claims = [run.decision.summary, *run.decision.evidence]
    return [claim for claim in claims if claim]


def write_receipt(payload: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def receipt_to_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# Triage receipt {payload.get('issue', {}).get('id', 'unknown')}",
        "",
        f"- generated at: `{payload.get('generated_at', 'unknown')}`",
        f"- mode: `{payload.get('mode', 'unknown')}`",
        f"- provider: `{payload.get('provider', 'unknown')}`",
        f"- model: `{payload.get('model', 'unknown')}`",
        f"- command: `{payload.get('command', 'unknown')}`",
    ]
    sdk = payload.get("sdk", {}) if isinstance(payload.get("sdk"), dict) else {}
    lines.extend(
        [
            f"- openminion: `{sdk.get('version', 'not recorded')}`",
            f"- session: `{sdk.get('session_id')}`",
            f"- run id: `{sdk.get('run_id')}`",
            f"- run state: `{sdk.get('run_state')}`",
        ]
    )
    decision_markdown = str(payload.get("decision_markdown", ""))
    lines.extend(["", "## Decision", ""])
    if decision_markdown:
        lines.append(decision_markdown)
    else:
        lines.append("no validated decision was produced")
    lines.extend(["", "## Where each claim came from", ""])
    if payload.get("evidence_links_relinked"):
        lines.extend(
            [
                "The links below were recomputed from the recorded tool observations with the "
                "current linker. The recorded receipt file is unchanged.",
                "",
            ]
        )
    lines.extend(["| Claim | Tool | Match |", "|-------|------|-------|"])
    links = payload.get("evidence_links", [])
    if isinstance(links, list):
        for link in links:
            if not isinstance(link, dict):
                continue
            claim = str(link.get("claim", "")).replace("|", "\\|")
            tool = str(link.get("tool") or "unlinked")
            match = str(link.get("match", "none"))
            lines.append(f"| {claim} | {tool} | {match} |")
    lines.extend(["", "## Tool observations", ""])
    observations = payload.get("tool_observations", [])
    if isinstance(observations, list) and observations:
        for observation in observations:
            if not isinstance(observation, dict):
                continue
            arguments = observation.get("arguments", {})
            lines.append(
                f"- `{observation.get('tool')}` call {observation.get('sequence')}: "
                f"arguments `{json.dumps(arguments, sort_keys=True)}`"
            )
    else:
        lines.append("- no tool was called in this run")
    if payload.get("error"):
        lines.extend(
            [
                "",
                "## Error",
                "",
                f"- class: `{payload.get('error_class')}`",
                f"- kind: `{payload.get('error_kind')}`",
                f"- message: {payload.get('error')}",
            ]
        )
    return "\n".join(lines) + "\n"


def load_receipt(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} is not a triage receipt")
    return payload
