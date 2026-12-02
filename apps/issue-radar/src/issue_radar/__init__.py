"""Issue Radar — a repeatable issue-triage and release-notes agent for maintainers.

Built on the OpenMinion 0.1 Python SDK. The package is deliberately split into
deterministic plumbing (fetch, store, signals, report) and model-facing tools so
that every run is auditable and re-runnable without a model.
"""

__version__ = "1.0.0"
