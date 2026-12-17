"""Archive, read back and replay a precheck without a provider or HTTP requests."""

from __future__ import annotations

from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import Field

from .agent import Execution
from .models import PrecheckReport, RunInputs, Schema, Snapshot, TOOL_NAMES
from .protocol import Gate, json_object
from .tools import REVIEW_TOOL, ToolEvent


class RunPayload(Schema):
    schema_version: Literal[1] = 1
    run_id: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int = Field(ge=0)
    sdk_version: str
    inputs: RunInputs
    execution: Execution
    tool_calls: list[ToolEvent]
    observations: list[Snapshot]
    record: PrecheckReport


class Archive(Schema):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    payload: RunPayload


def _hash_dict(payload: dict) -> str:
    data = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
    )
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def payload_hash(payload: RunPayload) -> str:
    return _hash_dict(payload.model_dump(mode="json"))


def read_and_verify(path: Path, *, expected_sha256: str | None = None) -> Archive:
    with path.open("rb") as stream:
        raw = stream.read(512 * 1024 + 1)
    if len(raw) > 512 * 1024:
        raise ValueError("Archive exceeds the replay size limit.")
    # JSON duplicates are rejected before validation. Validate the JSON form to retain typed dates.
    json_object(raw)
    archive = Archive.model_validate_json(raw)
    digest = _hash_dict(json.loads(raw)["payload"])
    if not hmac.compare_digest(archive.sha256, digest):
        raise ValueError("Archive SHA-256 does not match its payload.")
    if expected_sha256 is not None:
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("Expected SHA-256 must be 64 lowercase hexadecimal characters.")
        if not hmac.compare_digest(expected_sha256, digest):
            raise ValueError("Archive SHA-256 does not match the expected digest.")
    _verify_payload(archive.payload)
    return archive


def _verify_payload(payload: RunPayload) -> None:
    gate = Gate(payload.inputs)
    for snapshot in payload.observations:
        gate.ingest(snapshot)
    if gate.report != payload.record:
        raise ValueError("Decision replay differs from the archived record.")
    calls = [call for call in payload.tool_calls if call.disposition == "observed"]
    expected = [(TOOL_NAMES[snapshot.step], snapshot.status) for snapshot in payload.observations]
    if [(call.name, call.status) for call in calls] != expected:
        raise ValueError("HTTP observations do not match the tool trace.")

    execution = payload.execution
    if execution.state == "completed" and gate.next_step is not None:
        raise ValueError("A completed run has an incomplete precheck.")
    if execution.mode == "agent" and execution.state == "completed":
        decisions = [call.decision for call in payload.tool_calls
                     if call.name == REVIEW_TOOL and call.disposition == "accepted"]
        if (execution.provider != "ollama" or not execution.model or not execution.model_digest
                or not execution.ollama_version
                or execution.model_decision != gate.report.outcome.upper()
                or not decisions or decisions[-1] != execution.model_decision
                or not _agent_tool_evidence(payload)):
            raise ValueError("A completed agent run lacks matching model and review evidence.")
    if execution.mode == "demo" and (execution.provider or execution.model or execution.model_decision
                                     or execution.sdk_interface or execution.turns or execution.agent_trace):
        raise ValueError("A tool-only run cannot carry a model identity or judgment.")


def _agent_tool_evidence(payload: RunPayload) -> bool:
    execution = payload.execution
    if execution.sdk_interface == "Agent":
        return bool(
            execution.sdk_run_id and execution.sdk_run_state == "completed" and execution.model_reply
            and execution.agent_trace and execution.agent_trace.matches(payload.run_id, payload.tool_calls)
        )
    if execution.sdk_interface == "LLMCTL":
        delivered = (
            (call.name, call.decision) for turn in execution.turns
            if turn.provider_created_at and turn.output_tokens
            for call in turn.calls
        )
        return all((call.name, call.decision) in delivered for call in payload.tool_calls)
    return False


def write_and_verify(path: Path, payload: RunPayload) -> Archive:
    _verify_payload(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    archive = Archive(sha256=payload_hash(payload), payload=payload)
    with NamedTemporaryFile(dir=path.parent, prefix=".verdictgate-", delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write((archive.model_dump_json(indent=2) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            # Publish only a complete file. A concurrent writer cannot clobber an archive.
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return read_and_verify(path, expected_sha256=archive.sha256)
