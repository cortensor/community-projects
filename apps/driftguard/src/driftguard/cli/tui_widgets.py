"""Reusable widgets and brand logo for DriftGuard's Antigravity CLI TUI."""

from __future__ import annotations

from typing import Any

from rich.text import Text
from textual.app import ComposeResult
from textual.widgets import ListItem, Static

from driftguard.cli.tui_data import KIND_LABELS

BLOCK_LOGO = (
    "[#FFFFFF]▄███▄ [/]\n"
    "[#D4D4D8]██▀ ██[/]\n"
    "[#A1A1AA]██▄ ██[/]\n"
    "[#71717A]▀███▀ [/]"
)


class IssueSelectorItem(ListItem):
    """Borderless selector row inspired by the Antigravity CLI menu."""

    def __init__(self, index: int, finding: dict[str, Any], selected: bool = False) -> None:
        super().__init__()
        self.issue_index = index
        self.finding = finding
        self._label = Static(self._render_text(selected))

    def _render_text(self, selected: bool) -> Text:
        claim = self.finding.get("claim", {})
        kind = KIND_LABELS.get(claim.get("kind", ""), "Doc Mismatch")
        src = claim.get("source_file", "docs")
        line = claim.get("line_number", 1)
        prefix = "> " if selected else "  "
        text = Text()
        text.append(prefix, style="bold #F1F3F7" if selected else "#5C6373")
        text.append(f"{kind:<15}", style="bold #FFFFFF" if selected else "#C4C9D4")
        text.append(f"{src}:{line}", style="#A1A1AA" if selected else "#6E7687")
        return text

    def set_selected(self, selected: bool) -> None:
        self._label.update(self._render_text(selected))

    def compose(self) -> ComposeResult:
        yield self._label
