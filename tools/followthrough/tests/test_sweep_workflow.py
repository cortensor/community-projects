"""The scheduled daily sweep workflow (ADR 0029): labels reader, read-only, straight to Pages, never a commit."""

from __future__ import annotations

import re
from pathlib import Path

from followthrough import config

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "sweep.yml"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_daily_schedule_on_an_odd_minute_and_by_hand() -> None:
    text = _text()
    cron = re.search(r'cron: "(\d+) (\d+) \* \* \*"', text)
    assert cron and int(cron.group(1)) % 2 == 1
    assert "workflow_dispatch:" in text


def test_read_only_contents_and_no_commit_or_push() -> None:
    text = _text()
    assert "contents: read" in text and "pages: write" in text and "id-token: write" in text
    assert "contents: write" not in text
    for needle in ("git push", "git commit", "git add", "secrets."):
        assert needle not in text


def test_labels_reader_without_a_model_key() -> None:
    text = _text()
    assert "--live" in text and "--reader labels" in text
    assert "ANTHROPIC_API_KEY" not in text and "--draft" not in text
    assert 'load("pages")["latest_repo"]' in text  # the repository comes from config, not the workflow


def test_rate_limit_is_waited_out_within_the_job_time() -> None:
    text = _text()
    gh = config.load("policy")["github"]
    budget = int(re.search(rf'{gh["rate_limit_wait_env"]}: "(\d+)"', text).group(1))
    minutes = int(re.search(r"timeout-minutes: (\d+)", text).group(1))
    assert minutes == 150 and 3600 <= budget < minutes * 60  # one full reset fits, and the job still ends itself


def test_conditional_request_cache_is_kept_between_runs() -> None:
    text = _text()
    assert "path: state/cache" in text and "restore-keys: etag-" in text
    assert "if: ${{ always() }}" in text  # a failed sweep still keeps the answers it got


def test_same_pages_group_and_whole_site_built() -> None:
    text = _text()
    assert "group: pages" in text and "cancel-in-progress: false" in text
    assert "scripts/build_pages.py runs _site runs-latest" in text
    assert "find _site -name index.html | wc -l" in text  # the number is checked against a real build (test_pages_workflow)
    assert "key: latest-run-${{ github.run_id }}" in text  # pages.yml restores it (test_pages_workflow)


def test_does_nothing_while_the_repository_is_private() -> None:
    assert "if: ${{ !github.event.repository.private }}" in _text()


def test_actions_pinned_like_the_pages_workflow() -> None:
    pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    pinned = dict(re.findall(r"uses: ([\w./-]+)@(\S+)", pages))
    for action, version in re.findall(r"uses: ([\w./-]+)@(\S+)", _text()):
        if action in pinned:
            assert version == pinned[action], action
