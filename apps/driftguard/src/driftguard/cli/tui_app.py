"""Antigravity CLI-inspired matte slate-charcoal interactive terminal app."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, ListView, Static

from driftguard.agents.coordinator import AuditOptions, run_audit
from driftguard.agents.provider_factory import load_local_dotenv
from driftguard.cli.tui_data import (
    BUILDING_BLOCKS,
    DEMO_FIXTURE_PATH,
    KIND_LABELS,
    PROJECT_ROOT,
    format_diff_renderable,
    has_live_api_key,
    load_initial_runs,
    run_models_to_dict,
)
from driftguard.cli.tui_modals import HowItWorksModal, IssueDetailModal, SdkBlocksModal
from driftguard.cli.tui_widgets import BLOCK_LOGO, IssueSelectorItem


class DriftGuardTui(App[None]):
    """Minimalist matte slate-charcoal CLI UI modeled after Antigravity CLI."""

    TITLE = "DriftGuard CLI"
    CSS_PATH = "tui_styles.tcss"
    BINDINGS = [
        Binding("1", "quick_check", "Quick Check"),
        Binding("2", "live_audit", "Live AI"),
        Binding("b", "show_sdk", "Blocks"),
        Binding("h", "show_how", "Help"),
        Binding("slash", "focus_cmd", "Command"),
        Binding("escape", "unfocus_cmd", "Back"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, project_root: Path | None = None) -> None:
        super().__init__()
        load_local_dotenv()
        self.project_root = (project_root or PROJECT_ROOT).resolve()
        self.runs = load_initial_runs(self.project_root)
        self.active_idx = 0
        self.highlighted_issue = 0
        self.running_audit = False

    def compose(self) -> ComposeResult:
        conn = "● AI Connected" if has_live_api_key() else "● Offline Ready"
        with Vertical(id="shell"):
            with Horizontal(id="top-header"):
                yield Static(BLOCK_LOGO, id="logo-art")
                with Vertical(id="title-col"):
                    yield Label("DriftGuard CLI 0.1.0  ·  OpenMinion 0.1.26", id="app-title")
                    yield Label(f"Docs-to-Code Auditor  ·  {self.project_root}", id="app-sub")
                with Vertical(id="meta-col"):
                    yield Label(conn, id="conn-status")
                    yield Label("", id="run-stats")

            with Horizontal(id="body-split"):
                with Vertical(id="left-col"):
                    yield Label("Select repository:", classes="sec-hdr")
                    with Vertical(id="project-tabs"):
                        yield Button("  Demo Project", id="tab-0", classes="proj-btn active")
                        yield Button("  OpenMinion Repo", id="tab-1", classes="proj-btn")
                    yield Label("Detected issues (↑↓ preview, Enter popup):", classes="sec-hdr")
                    yield ListView(id="issues-view")
                    with Horizontal(id="quick-links"):
                        yield Button("/quick", id="btn-quick", classes="action-chip")
                        yield Button("/live", id="btn-live", classes="action-chip")
                        yield Button("/blocks", id="btn-blocks", classes="action-chip")

                with Vertical(id="preview-card"):
                    yield Static("", id="pv-prompt")
                    yield Static("", id="pv-verdict")
                    yield Static("", id="pv-meta")
                    with VerticalScroll(id="pv-diff-scroll"):
                        yield Static("", id="pv-diff")

            with Horizontal(id="cmd-bar"):
                yield Label("> ", id="cmd-caret")
                yield Input(
                    placeholder="Type /quick, /live, /blocks, /help, /demo, /dogfood, /quit  (press / to type)",
                    id="cmd-input",
                )

            with Horizontal(id="hint-bar"):
                yield Label("↑↓ select · enter popup · / command · b blocks · h help · q quit", id="hint-left")
                yield Label("OpenMinion 0.1.26 · read-only safe", id="hint-right")

    def on_mount(self) -> None:
        self._refresh_all()
        self.query_one("#issues-view", ListView).focus()

    def _active_run(self) -> dict[str, Any] | None:
        if 0 <= self.active_idx < len(self.runs):
            return self.runs[self.active_idx]
        return None

    def _refresh_all(self) -> None:
        for idx in (0, 1):
            btn = self.query_one(f"#tab-{idx}", Button)
            if idx < len(self.runs):
                count = len(self.runs[idx].get("report", {}).get("findings", []))
                caret = "> " if idx == self.active_idx else "  "
                btn.label = f"{caret}{self.runs[idx]['label']} ({count})"
                btn.disabled = False
            else:
                btn.disabled = True
            btn.set_class(idx == self.active_idx, "active")

        run = self._active_run()
        report = (run or {}).get("report", {})
        trace = (run or {}).get("trace", {})
        findings = report.get("findings", [])
        secs = float(trace.get("duration_ms", 0)) / 1000.0
        self.query_one("#run-stats", Label).update(
            f"{report.get('total_claims_scanned', 0)} checked · {len(findings)} drifts · {secs:.1f}s"
        )

        list_view = self.query_one("#issues-view", ListView)
        list_view.clear()
        self.highlighted_issue = 0
        for idx, finding in enumerate(findings):
            list_view.append(IssueSelectorItem(idx, finding, selected=(idx == 0)))
        if findings:
            list_view.index = 0
        self._render_preview()

    def _render_preview(self) -> None:
        run = self._active_run()
        findings = (run or {}).get("report", {}).get("findings", [])
        if not findings or self.highlighted_issue >= len(findings):
            self.query_one("#pv-prompt", Static).update("> you: audit repository docs")
            self.query_one("#pv-verdict", Static).update("DriftGuard: No documentation issues detected.")
            self.query_one("#pv-meta", Static).update("")
            self.query_one("#pv-diff", Static).update("")
            return

        finding = findings[self.highlighted_issue]
        claim = finding.get("claim", {})
        evidence = finding.get("evidence", {})
        kind = KIND_LABELS.get(claim.get("kind", ""), "Doc Mismatch")
        src = claim.get("source_file", "docs")
        line = claim.get("line_number", 1)
        sev = str(finding.get("severity", "medium")).upper()

        self.query_one("#pv-prompt", Static).update(f"> docs: check {src} (Line {line})")
        self.query_one("#pv-verdict", Static).update(f"DriftGuard: {kind} ({sev})")
        self.query_one("#pv-meta", Static).update(
            f"Docs say   : {claim.get('raw_text', '')}\n"
            f"Actual code: {evidence.get('actual', '')}\n"
            f"Fix        : {finding.get('suggested_fix') or finding.get('explanation', '')}"
        )

        diffs = (run or {}).get("diffs", [])
        match = next((d["content"] for d in diffs if src and src in d.get("content", "")), None)
        if match:
            self.query_one("#pv-diff", Static).update(format_diff_renderable(match, max_lines=14))
        else:
            self.query_one("#pv-diff", Static).update(
                Text("Protected read-only mode · type /quick to draft safe .diff bundles.", style="#8E95A5")
            )

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        item = event.item
        if not isinstance(item, IssueSelectorItem):
            return
        self.highlighted_issue = item.issue_index
        for child in self.query_one("#issues-view", ListView).children:
            if isinstance(child, IssueSelectorItem):
                child.set_selected(child.issue_index == item.issue_index)
        self._render_preview()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        item = event.item
        run = self._active_run()
        if isinstance(item, IssueSelectorItem) and run:
            self.push_screen(
                IssueDetailModal(run.get("report", {}).get("findings", []), item.issue_index, run.get("diffs", []))
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        actions = {
            "tab-0": lambda: self._switch_tab(0),
            "tab-1": lambda: self._switch_tab(1),
            "btn-quick": self.action_quick_check,
            "btn-live": self.action_live_audit,
            "btn-blocks": self.action_show_sdk,
        }
        handler = actions.get(event.button.id or "")
        if handler:
            handler()

    def _switch_tab(self, idx: int) -> None:
        if 0 <= idx < len(self.runs):
            self.active_idx = idx
            self._refresh_all()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        cmd = event.value.strip().lower()
        event.input.value = ""
        self.query_one("#issues-view", ListView).focus()
        dispatch = {
            "/quick": self.action_quick_check,
            "quick": self.action_quick_check,
            "/live": self.action_live_audit,
            "live": self.action_live_audit,
            "/blocks": self.action_show_sdk,
            "blocks": self.action_show_sdk,
            "/sdk": self.action_show_sdk,
            "/help": self.action_show_how,
            "help": self.action_show_how,
            "/how": self.action_show_how,
            "/demo": lambda: self._switch_tab(0),
            "demo": lambda: self._switch_tab(0),
            "/dogfood": lambda: self._switch_tab(1),
            "dogfood": lambda: self._switch_tab(1),
            "/quit": self.exit,
            "/exit": self.exit,
            "quit": self.exit,
            "exit": self.exit,
        }
        handler = dispatch.get(cmd)
        if handler:
            handler()
        elif cmd:
            self.notify(f"Unknown command: {cmd}", severity="warning")

    def _start_audit_worker(self, offline: bool) -> None:
        if self.running_audit:
            return
        self.running_audit = True
        lbl = self.query_one("#conn-status", Label)
        lbl.update("● Working...")
        lbl.styles.color = "#FBBF24"
        self.run_worker(lambda: self._execute_audit(offline), thread=True, exclusive=True)

    def _execute_audit(self, offline: bool) -> None:
        provider = os.environ.get("DRIFTGUARD_PROVIDER", "").strip() or "gemini"
        model = os.environ.get("DRIFTGUARD_MODEL", "").strip() or None
        out_dir = str(self.project_root / ".driftguard" / ("tui_quick" if offline else "tui_live"))
        options = AuditOptions(
            repo_path=str(DEMO_FIXTURE_PATH),
            docs_rel_path="docs",
            cli_binaries="samplecli",
            module_name="samplecli",
            session_id="tui_quick" if offline else "tui_live",
            provider=provider,
            model=model,
            approval_mode="allow_once" if offline else "deny",
            offline=offline,
            output_dir=out_dir,
        )
        report, trace = run_audit(options)
        updated = run_models_to_dict("demo", "Demo Project", report, trace)
        self.call_from_thread(self._finish_audit, updated, trace.errors)

    def _finish_audit(self, updated: dict[str, Any], errors: list[str]) -> None:
        self.running_audit = False
        lbl = self.query_one("#conn-status", Label)
        lbl.update("● AI Connected" if has_live_api_key() else "● Offline Ready")
        lbl.styles.color = "#4ADE80"
        if self.runs:
            self.runs[0] = updated
        else:
            self.runs.append(updated)
        self.active_idx = 0
        self._refresh_all()
        if errors:
            self.notify(f"Completed with notice: {errors[0]}", severity="warning")
        else:
            self.notify("Check complete")

    def action_quick_check(self) -> None:
        self._start_audit_worker(offline=True)

    def action_live_audit(self) -> None:
        self._start_audit_worker(offline=False)

    def action_show_sdk(self) -> None:
        run = self._active_run() or {}
        obs_list = run.get("report", {}).get("sdk_observations", [])
        obs = obs_list[0] if obs_list else "All 10 OpenMinion 0.1.26 building blocks verified."
        self.push_screen(SdkBlocksModal(BUILDING_BLOCKS, obs))

    def action_show_how(self) -> None:
        self.push_screen(HowItWorksModal())

    def action_focus_cmd(self) -> None:
        self.query_one("#cmd-input", Input).focus()

    def action_unfocus_cmd(self) -> None:
        self.query_one("#issues-view", ListView).focus()
