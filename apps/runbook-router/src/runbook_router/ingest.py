"""Ingest pipeline: runbook files -> SDK skills -> local ledger.

``ingest`` is idempotent per file digest: unchanged files are skipped unless
``force`` is set, a changed file is re-ingested and admitted as a new version,
and the previous version stays in the ledger so old citations can still be
verified.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .catalog import Document, load_runbooks
from .ledger import Drift, Ledger
from .sdk import SDKError, SkillSDK


@dataclass
class IngestResult:
    skill_id: str
    name: str
    path: str
    sdk_version: str
    content_sha256: str
    action: str  # "ingested" | "skipped" | "refreshed"
    warnings: list[str] = field(default_factory=list)


@dataclass
class IngestReport:
    results: list[IngestResult] = field(default_factory=list)
    failures: list[dict[str, str]] = field(default_factory=list)

    @property
    def ingested(self) -> list[IngestResult]:
        return [result for result in self.results if result.action != "skipped"]

    def table(self) -> str:
        lines = [f"{'skill_id'.ljust(40)}  {'version'.ljust(16)}  action"]
        for result in self.results:
            lines.append(f"{result.skill_id.ljust(40)}  {result.sdk_version[:16].ljust(16)}  {result.action}")
        for failure in self.failures:
            lines.append(f"FAILED {failure['skill_id']}: {failure['error']}")
        return "\n".join(lines)


def _admit(sdk: SkillSDK, result: IngestResult) -> None:
    """Admit an ingested version; a draft version is not selectable."""

    expected = "none"
    current = [skill for skill in sdk.list_skills() if skill.get("skill_id") == result.skill_id]
    if current:
        expected = str(current[0].get("version_hash") or "none")
    try:
        sdk.admit(result.skill_id, result.sdk_version, expected_active=expected)
    except SDKError as exc:
        # A concurrent ingest can move the active hash under us; retry once with
        # the freshly observed hash instead of failing the whole run.
        if exc.code == "SKILL_ADMISSION_VALIDATION_FAILED":
            fresh = [skill for skill in sdk.list_skills() if skill.get("skill_id") == result.skill_id]
            retry_expected = str(fresh[0].get("version_hash") or "none") if fresh else "none"
            if retry_expected != expected:
                sdk.admit(result.skill_id, result.sdk_version, expected_active=retry_expected)
                return
        raise


def ingest_documents(
    documents: list[Document],
    *,
    sdk: SkillSDK,
    ledger: Ledger,
    force: bool = False,
    admit: bool = True,
) -> IngestReport:
    report = IngestReport()
    for document in documents:
        active = ledger.active_version(document.skill_id)
        if active and active.content_sha256 == document.sha256 and not force:
            report.results.append(
                IngestResult(
                    skill_id=document.skill_id,
                    name=document.name,
                    path=document.path,
                    sdk_version=active.sdk_version,
                    content_sha256=document.sha256,
                    action="skipped",
                )
            )
            continue
        try:
            payload = sdk.ingest(document.path)
            skill_id = str(payload.get("skill_id") or document.skill_id)
            version = str(payload.get("version_hash") or "")
            result = IngestResult(
                skill_id=skill_id,
                name=document.name,
                path=document.path,
                sdk_version=version,
                content_sha256=document.sha256,
                action="refreshed" if active else "ingested",
                warnings=[str(item) for item in (payload.get("warnings") or [])],
            )
            if admit:
                _admit(sdk, result)
            stored = document
            if skill_id != document.skill_id:
                stored = Document(
                    skill_id=skill_id,
                    name=document.name,
                    path=document.path,
                    text=document.text,
                    front=document.front,
                    sha256=document.sha256,
                    marker_start=document.marker_start,
                    marker_end=document.marker_end,
                )
            ledger.record_ingest(stored, version)
            report.results.append(result)
        except SDKError as exc:
            report.failures.append({"skill_id": document.skill_id, "error": f"{exc.code}: {exc}"})
    return report


def ingest_directory(
    directory: str | Path,
    *,
    sdk: SkillSDK,
    ledger: Ledger,
    force: bool = False,
    admit: bool = True,
) -> IngestReport:
    return ingest_documents(
        load_runbooks(directory), sdk=sdk, ledger=ledger, force=force, admit=admit
    )


def drift_report(documents: list[Document], ledger: Ledger) -> list[Drift]:
    return ledger.drift(documents)
