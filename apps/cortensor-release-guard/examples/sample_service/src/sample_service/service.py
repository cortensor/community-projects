"""Sample release service core logic (v0.2.0)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReleaseManifest:
    """Immutable manifest produced before tagging a release."""

    service_name: str
    version: str
    artifact_count: int


class ReleasePackager:
    """Builds release manifests (replaced LegacyExporter in v0.2.0)."""

    def __init__(self, service_name: str) -> None:
        self.service_name = service_name

    def build_manifest(self, version: str, files: list[str]) -> ReleaseManifest:
        return ReleaseManifest(
            service_name=self.service_name,
            version=version,
            artifact_count=len(files),
        )


def compute_checksum_tag(version: str) -> str:
    return f"manifest-{version}"
