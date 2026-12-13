"""Async Textual pilot tests for DriftGuard's Antigravity CLI-style TUI."""

from __future__ import annotations

import asyncio

from textual.widgets import Input, Label, Static

from driftguard.cli.tui_app import DriftGuardTui
from driftguard.cli.tui_modals import HowItWorksModal, IssueDetailModal, SdkBlocksModal


def test_tui_navigation_and_modals() -> None:
    async def _run() -> None:
        app = DriftGuardTui()
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            assert len(app.runs) >= 1

            # Right live preview is populated immediately on launch
            pv_prompt = str(app.query_one("#pv-prompt", Static).render())
            assert "docs:" in pv_prompt

            # Enter opens IssueDetailModal and Right advances to next issue
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, IssueDetailModal)
            assert str(app.screen.query_one("#docs-say", Static).render()) != ""
            assert str(app.screen.query_one("#actual-code", Static).render()) != ""
            if len(app.screen.findings) > 1:
                await pilot.press("right")
                await pilot.pause()
                assert "Issue 2 of" in str(app.screen.query_one("#issue-counter", Label).render())
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, IssueDetailModal)

            # Slash command bar test: focus via '/', type '/blocks' + enter
            await pilot.press("slash")
            await pilot.pause()
            cmd_input = app.query_one("#cmd-input", Input)
            assert app.focused is cmd_input
            cmd_input.value = "/blocks"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, SdkBlocksModal)
            await pilot.press("escape")
            await pilot.pause()

            # 'h' opens HowItWorksModal
            await pilot.press("h")
            await pilot.pause()
            assert isinstance(app.screen, HowItWorksModal)
            await pilot.press("escape")
            await pilot.pause()

            # Switch tab via /dogfood when dogfood run exists
            if len(app.runs) > 1:
                await pilot.press("slash")
                await pilot.pause()
                app.query_one("#cmd-input", Input).value = "/dogfood"
                await pilot.press("enter")
                await pilot.pause()
                assert app.active_idx == 1

    asyncio.run(_run())
