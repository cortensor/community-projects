"""scope-audit: check OpenMinion tool declarations against tool behaviour."""

from .report import AuditResult, run_audit
from .rules import Finding
from .scan import ToolDecl, scan_source, scan_tree

__all__ = ["AuditResult", "Finding", "ToolDecl", "run_audit", "scan_source", "scan_tree"]
__version__ = "0.1.0"
