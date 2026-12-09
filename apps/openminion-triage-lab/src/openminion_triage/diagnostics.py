from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

EXERCISED = "exercised"
FAILED = "failed"
SKIPPED = "skipped"

STATUSES = (EXERCISED, FAILED, SKIPPED)


@dataclass
class Probe:
    name: str
    status: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


@dataclass
class DiagnosticsReport:
    provider: str = "unknown"
    model: str = "unknown"
    mode: str = "offline"
    generated_at: str = ""
    sdk_version: str = "not recorded"
    probes: list[Probe] = field(default_factory=list)
    runs: list[dict[str, Any]] = field(default_factory=list)
    rough_edges: list[str] = field(default_factory=list)

    def record(self, name: str, status: str, detail: str) -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown probe status {status!r}")
        self.probes.append(Probe(name=name, status=status, detail=detail))

    def add_run(self, run: dict[str, Any]) -> None:
        self.runs.append(run)

    def add_rough_edge(self, edge: str) -> None:
        if edge not in self.rough_edges:
            self.rough_edges.append(edge)

    @property
    def exercised_count(self) -> int:
        return sum(1 for probe in self.probes if probe.status == EXERCISED)

    @property
    def failed_count(self) -> int:
        return sum(1 for probe in self.probes if probe.status == FAILED)

    @property
    def skipped_count(self) -> int:
        return sum(1 for probe in self.probes if probe.status == SKIPPED)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> DiagnosticsReport:
        report = cls(
            provider=str(payload.get("provider", "unknown")),
            model=str(payload.get("model", "unknown")),
            mode=str(payload.get("mode", "offline")),
            generated_at=str(payload.get("generated_at", "")),
            sdk_version=str(payload.get("sdk_version", "not recorded")),
        )
        for probe in payload.get("probes", []):
            report.record(
                str(probe.get("name", "unknown")),
                str(probe.get("status", SKIPPED)),
                str(probe.get("detail", "")),
            )
        report.runs = list(payload.get("runs", []))
        report.rough_edges = list(payload.get("rough_edges", []))
        return report

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "mode": self.mode,
            "generated_at": self.generated_at,
            "sdk_version": self.sdk_version,
            "summary": {
                "probes": len(self.probes),
                "exercised": self.exercised_count,
                "failed": self.failed_count,
                "skipped": self.skipped_count,
                "runs": len(self.runs),
            },
            "probes": [probe.to_dict() for probe in self.probes],
            "runs": self.runs,
            "rough_edges": self.rough_edges,
        }

    def to_markdown(self) -> str:
        lines = [
            "# OpenMinion triage lab diagnostics",
            "",
            f"- provider: `{self.provider}`",
            f"- model: `{self.model}`",
            f"- mode: `{self.mode}`",
            f"- openminion: `{self.sdk_version}`",
            f"- probes: {len(self.probes)} ({self.exercised_count} exercised, "
            f"{self.failed_count} failed, {self.skipped_count} skipped)",
            f"- agent runs: {len(self.runs)}",
        ]
        if self.generated_at:
            lines.append(f"- generated at: `{self.generated_at}`")
        lines.extend(
            [
                "",
                "## Building blocks exercised",
                "",
                "| Building block | Status | Detail |",
                "|----------------|--------|--------|",
            ]
        )
        for probe in self.probes:
            detail = probe.detail.replace("|", "\\|")
            lines.append(f"| {probe.name} | {probe.status} | {detail} |")
        lines.extend(["", "## Rough edges and bugs", ""])
        if self.rough_edges:
            lines.extend(f"- {edge}" for edge in self.rough_edges)
        else:
            lines.append("- none observed in this run")
        if self.runs:
            lines.extend(["", "## Runs", ""])
            for run in self.runs:
                lines.append(
                    f"- `{run.get('issue_id', 'unknown')}`: "
                    f"session `{run.get('session_id')}`, state `{run.get('run_state')}`, "
                    f"tools `{run.get('tools')}`, error `{run.get('error_kind') or 'none'}`"
                )
        return "\n".join(lines) + "\n"
