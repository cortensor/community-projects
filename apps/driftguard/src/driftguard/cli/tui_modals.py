"""Matte slate-charcoal ModalScreen popups for DriftGuard TUI."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Label, Static

from driftguard.cli.tui_data import KIND_LABELS, format_diff_renderable


class IssueDetailModal(ModalScreen[None]):
    """Focused popup inspecting one documentation drift issue and its safe diff."""

    BINDINGS = [
        Binding("escape", "dismiss_modal", "Close"),
        Binding("left", "prev_issue", "Prev"),
        Binding("right", "next_issue", "Next"),
    ]

    def __init__(self, findings: list[dict[str, Any]], index: int, diffs: list[dict[str, str]]) -> None:
        super().__init__()
        self.findings = findings
        self.index = index
        self.diffs = diffs

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            with Vertical(id="modal-head"):
                yield Label("", id="modal-title")
                yield Label("", id="modal-sub")
            with Horizontal(id="compare-row"):
                with Vertical(classes="cmp-card"):
                    yield Label("What the docs say", classes="card-lbl")
                    yield Static("", id="docs-say", classes="card-val")
                with Vertical(classes="cmp-card last"):
                    yield Label("What the code actually has", classes="card-lbl")
                    yield Static("", id="actual-code", classes="card-val")
            with Vertical(classes="section-card"):
                yield Label("Recommended fix", classes="card-lbl")
                yield Static("", id="fix-body", classes="card-val")
            with Vertical(classes="section-card"):
                yield Label("Safe Fix Preview", id="patch-title", classes="card-lbl")
                with VerticalScroll(id="diff-scroll"):
                    yield Static("", id="diff-body", classes="card-val")
            with Horizontal(id="modal-foot"):
                yield Label("", id="issue-counter")
                yield Button("< Prev", id="btn-prev")
                yield Button("Next >", id="btn-next")
                yield Button("Close (Esc)", classes="btn-solid", id="btn-close")

    def on_mount(self) -> None:
        self._render_issue()

    def _matching_diff(self, source_file: str) -> str | None:
        for item in self.diffs:
            content = item.get("content", "")
            if source_file and source_file in content:
                return content
        return None

    def _render_issue(self) -> None:
        finding = self.findings[self.index]
        claim = finding.get("claim", {})
        evidence = finding.get("evidence", {})
        kind = KIND_LABELS.get(claim.get("kind", ""), "Doc Mismatch")
        src = claim.get("source_file", "unknown")
        line = claim.get("line_number", 1)
        sev = str(finding.get("severity", "medium")).upper()

        self.query_one("#modal-title", Label).update(f"{kind} in {src}  ({sev})")
        self.query_one("#modal-sub", Label).update(f"Line {line} in {src}")
        self.query_one("#docs-say", Static).update(str(claim.get("raw_text", "")))
        self.query_one("#actual-code", Static).update(str(evidence.get("actual", "")))
        fix = finding.get("suggested_fix") or finding.get("explanation") or "Update docs to match code."
        self.query_one("#fix-body", Static).update(str(fix))

        diff_text = self._matching_diff(src)
        if diff_text:
            self.query_one("#patch-title", Label).update("Safe Fix Preview (Ready · Original untouched)")
            self.query_one("#diff-body", Static).update(format_diff_renderable(diff_text, max_lines=18))
        else:
            self.query_one("#patch-title", Label).update("Safe Fix Preview (Protected Mode)")
            self.query_one("#diff-body", Static).update(
                "Original files are never edited automatically. Run /quick to draft safe .diff bundles."
            )
        self.query_one("#issue-counter", Label).update(f"Issue {self.index + 1} of {len(self.findings)}")

    def action_dismiss_modal(self) -> None:
        self.dismiss()

    def action_prev_issue(self) -> None:
        if len(self.findings) > 1:
            self.index = (self.index - 1) % len(self.findings)
            self._render_issue()

    def action_next_issue(self) -> None:
        if len(self.findings) > 1:
            self.index = (self.index + 1) % len(self.findings)
            self._render_issue()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-prev":
            self.action_prev_issue()
        elif event.button.id == "btn-next":
            self.action_next_issue()
        elif event.button.id == "btn-close":
            self.dismiss()


class SdkBlocksModal(ModalScreen[None]):
    """Modal displaying all 10 OpenMinion 0.1.26 SDK building blocks & telemetry."""

    BINDINGS = [Binding("escape", "dismiss", "Close")]

    def __init__(self, blocks: list[tuple[str, str]], obs: str) -> None:
        super().__init__()
        self.blocks = blocks
        self.obs = obs

    def compose(self) -> ComposeResult:
        with Vertical(id="sdk-box"):
            yield Label("OpenMinion 0.1.26 SDK Proof", id="sdk-title")
            yield Static(self.obs, id="sdk-obs")
            yield DataTable(id="sdk-table")
            yield Button("Close (Esc)", classes="btn-solid", id="btn-sdk-close")

    def on_mount(self) -> None:
        table = self.query_one("#sdk-table", DataTable)
        table.add_columns("#", "Building Block", "SDK Surface", "Status")
        for idx, (name, surface) in enumerate(self.blocks, start=1):
            table.add_row(str(idx), name, surface, "READY")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()


class HowItWorksModal(ModalScreen[None]):
    """Plain-English 4-step walkthrough modal."""

    BINDINGS = [Binding("escape", "dismiss", "Close")]

    def compose(self) -> ComposeResult:
        with Vertical(id="how-box"):
            yield Label("How DriftGuard Works", id="how-title")
            yield Static("1. Read your docs  - Scans Markdown guides for paths, CLI commands, and imports.", classes="how-step")
            yield Static("2. Check real code - Verifies every claim deterministically against the codebase.", classes="how-step")
            yield Static("3. Safe approval   - Never overwrites source files automatically.", classes="how-step")
            yield Static("4. AI summary      - Explains drifts clearly and prepares safe .diff previews.", classes="how-step")
            yield Button("Close (Esc)", classes="btn-solid", id="btn-how-close")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()
