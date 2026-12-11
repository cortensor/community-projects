"""Per-building-block probes: small known-answer experiments run against one OpenMinion home.

PROBE_PATHS lists the registered probes as "module:attribute" import paths (an instance, or a class
with a no-argument constructor): one probe per building block, defined in probes/blocks.py. Tests
and callers may pass their own paths to run_probes.
"""
from __future__ import annotations

from hallmarked.probes.base import (PROBE_STATUSES, Probe, ProbeContext, ProbeResult, load_probe,
                                    probe_path, run_probes)

PROBE_PATHS: list[str] = [
    f"hallmarked.probes.blocks:{name}" for name in (
        "ExecutionProbe", "StructuredOutputProbe", "ToolsProbe", "PermissionsProbe", "SessionsProbe", "SkillsProbe",
        "MemoryProbe", "TasksProbe", "McpProbe", "DelegationProbe", "DaemonProbe", "DiagnosticsProbe")]

__all__ = ["PROBE_PATHS", "PROBE_STATUSES", "Probe", "ProbeContext", "ProbeResult", "load_probe",
           "probe_path", "run_probes"]
