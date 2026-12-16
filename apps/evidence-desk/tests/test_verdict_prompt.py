"""The gatherer prompt must make the model call the read-only tools.

Round-1 real-model runs injected the whole grounding bundle (source text +
pre-extracted quotes) into the prompt and recorded ``tool_calls: 0``.
These tests pin the round-2 design: no source text, no quotes in the
prompt; the tools are the only way to see evidence.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from evidence_desk import tools as desk_tools
from evidence_desk.grounding import read_source
from evidence_desk.memory_store import ClaimMemory
from evidence_desk.workflow import build_gather_prompt, deterministic_draft

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "fixtures" / "northwind-release.md"
CLAIM = "Northwind Rail revenue rose 12% to $4.2 million in the third quarter"
REFERENCE = datetime(2026, 12, 12, 3, 0, tzinfo=timezone.utc)


def test_prompt_contains_no_source_text_or_quotes(tmp_path):
    source = read_source(str(SOURCE))
    with ClaimMemory(tmp_path / "claims.db") as memory:
        draft = deterministic_draft(
            CLAIM, [source], memory, reference_time=REFERENCE
        )
    prompt = build_gather_prompt(CLAIM, [source])
    # The claim itself is in the prompt; the source sentence that supports
    # it (with its trailing period / surrounding text) must not be.
    assert CLAIM in prompt
    assert "northwind-release.md" in prompt
    for quote in draft.supporting_quotes:
        assert quote.text not in prompt
    assert source.text not in prompt
    # Tool-first instructions are explicit.
    assert "extract_quotes" in prompt
    assert "check_figures" in prompt


def test_check_figures_tool_uses_registry():
    desk_tools.register_sources([read_source(str(SOURCE))])
    ok = json.loads(desk_tools.check_figures(CLAIM))
    assert ok["consistent"] is True
    assert ok["matched_figures"] == ["12%", "$4.2 million"]
    bad = json.loads(
        desk_tools.check_figures(
            "Northwind Rail revenue rose 18% to $5.1 million"
        )
    )
    assert bad["consistent"] is False
    assert bad["mismatched_figures"] == ["18%", "$5.1 million"]


def test_read_only_tools_include_check_figures():
    names = {t.__name__ for t in desk_tools.READ_ONLY_TOOLS}
    assert {"list_sources", "extract_quotes", "extract_figures",
            "check_figures"} <= names
