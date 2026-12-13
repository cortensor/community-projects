"""Unit tests for AST Python symbol inspection."""

from driftguard.domain.python_symbol_inspector import inspect_python_source


def test_extracts_all_lazy_exports_and_definitions() -> None:
    src = '''
__all__ = ["AuditEngine", "RunSummary"]
_LAZY_EXPORTS = {"LazyRunner": ("pkg.sub", "LazyRunner")}

class AuditEngine:
    pass

def RunSummary(repo: str, strict: bool = False) -> str:
    return repo
'''
    exports = inspect_python_source(src)
    assert exports.has_symbol("AuditEngine") is True
    assert exports.has_symbol("RunSummary") is True
    assert exports.has_symbol("LazyRunner") is True
    assert exports.has_symbol("LegacyRunner") is False
    assert exports.call_signatures["RunSummary"] == ["repo", "strict"]
