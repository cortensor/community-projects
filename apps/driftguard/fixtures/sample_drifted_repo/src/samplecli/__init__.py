"""Sample target package with deterministic public exports."""

__all__ = ["AuditEngine", "RunSummary"]


class AuditEngine:
    """Simulated audit runner used in offline DriftGuard fixtures."""


def RunSummary(project_name: str) -> str:
    """Return a concise summary line for a project."""
    return f"summary:{project_name}"
