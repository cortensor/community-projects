from minion_triage.models import IssueTriage, TriageReport
from minion_triage.render import render_markdown


def _report() -> TriageReport:
    return TriageReport(
        repo="owner/name",
        issue_count=2,
        highlights="Look at the crash first.",
        items=[
            IssueTriage(
                number=2,
                title="Minor typo in README",
                category="docs",
                priority="P3",
                summary="One typo.",
                suggested_labels=["docs"],
                needs_info=False,
                rationale="Cosmetic.",
            ),
            IssueTriage(
                number=1,
                title="Crash on startup",
                category="bug",
                priority="P0",
                summary="App crashes.",
                suggested_labels=["bug"],
                needs_info=True,
                rationale="Blocks all users.",
            ),
        ],
    )


def test_render_groups_by_priority_order():
    md = render_markdown(_report())
    assert md.index("## P0") < md.index("## P3")
    assert "#1 Crash on startup" in md
    assert "needs info" in md
    assert "Look at the crash first." in md


def test_render_skips_empty_priority_groups():
    md = render_markdown(_report())
    assert "## P1" not in md
    assert "## P2" not in md


def test_clean_highlights():
    from minion_triage.agent import _clean_highlights

    assert _clean_highlights("triage: Look at #1 first.") == "Look at #1 first."
    assert (
        _clean_highlights(
            "I could not safely update the task conditions. Please restate "
            "the current task and its required conditions."
        )
        is None
    )
    leaked = (
        'triage: {"tool_call": {"name": "respond", "arguments": '
        '{"answer": "Fix #1052 first."}}}'
    )
    assert _clean_highlights(leaked) == "Fix #1052 first."
    assert _clean_highlights("   ") is None
