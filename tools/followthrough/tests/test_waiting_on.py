"""Who is waited on follows the action (ADR 0032): the "Waiting on" chip is derived from the line's action through
`config/policy.toml [waiting_by_action]`, and the maintainers' status label is shown on its own as "Label: …".

Before this, the chip took the reader's or the label's `waiting_on`, so a follow-up due on the contributor could say
"Waiting on: maintainer" and a reply owed by a maintainer could say "Waiting on: contributor"."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from followthrough import digest, results
from followthrough.agents import ReadOutcome
from followthrough.config import load
from followthrough.rules import NO_ACTION, Decision
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]
POLICY = load("policy")
BY_ACTION = POLICY["waiting_by_action"]
NOW = parse_ts("2026-12-17T18:33:35Z")
# The meaning of each action, from the CONTRIBUTING rules (README "How it decides"): who has to act next.
MEANING = {"FOLLOW_UP_DUE": "contributor", "TAKEOVER_ALLOWED": "contributor",
           "MAINTAINER_REPLY_PENDING": "maintainer", "READY_TO_VERIFY": "release"}


def _item(action: str, said: str | None, number: int = 7) -> dict:
    decision = Decision(number=number, action=action, reason="maintainer_asked", dates={"acted_on": date(2026, 12, 3)},
                        source="pr_activity", waiting_on=said)
    built = digest.build("o/r", NOW, "live", "model", [(ReadOutcome(number=number), decision)])
    return built["items"][0]


def test_the_map_covers_every_action_that_waits_on_someone() -> None:
    assert BY_ACTION == MEANING
    assert NO_ACTION not in BY_ACTION


@pytest.mark.parametrize("action", sorted(MEANING))
def test_each_action_sets_who_is_waited_on(action: str) -> None:
    for said in (None, "maintainer", "contributor", "release"):
        assert _item(action, said)["waiting_on"] == MEANING[action]


def test_no_action_keeps_what_the_reading_or_label_said() -> None:
    assert _item(NO_ACTION, "maintainer")["waiting_on"] == "maintainer"
    assert _item(NO_ACTION, None)["waiting_on"] is None


def test_waiting_for_reads_the_given_map() -> None:
    assert digest.waiting_for("FOLLOW_UP_DUE", "maintainer", {"FOLLOW_UP_DUE": "release"}) == "release"
    assert digest.waiting_for("FOLLOW_UP_DUE", "maintainer", {}) == "maintainer"


def _row_html(action: str, said: str, labels: list[str], lang: str = "en") -> str:
    item = {"number": 926, "action": action, "reason": "contributor_acted_last", "dates": {"asked_on": "2026-12-04", "reply_due": "2026-12-11", "acted_on": "2026-12-04"},
            "release_tag": None, "guard_rejected": False, "source": "pr_activity", "waiting_on": said, "pr": None}
    counts = {a: int(a == action) for a in (*MEANING, NO_ACTION)}
    old = {"schema": 1, "repo": "o/r", "as_of": "2026-12-17T18:33:35Z", "mode": "live", "reader": "model",
           "threads": 1, "counts": counts, "folded_prs": 0, "guard_rejected": 0, "read_failed": 0, "not_read": 0,
           "stopped": None, "items": [item]}
    snapshot = {"repo": "o/r", "threads": [{"number": 926, "is_pr": False, "labels": labels}]}
    doc = results.document(old, None, snapshot, POLICY["labels"]["status_prefix"])
    cfg = load("pages")
    page = results.render(doc, lang, cfg, frozen=True, logo_svg="", list_actions=POLICY["digest"]["list_actions"])
    start = page.index('<li class="row">')
    return page[start:page.index("</li>", start)]


def test_reply_owed_by_a_maintainer_on_a_contributor_labelled_thread() -> None:
    """The #926 shape: the contributor acted last in a pull request, the label still says contributor-in-progress."""
    row = _row_html("MAINTAINER_REPLY_PENDING", "contributor", ["status:contributor-in-progress"])
    assert "Waiting on: maintainer" in row and "Waiting on: contributor" not in row
    assert "Label: status:contributor-in-progress" in row


def test_follow_up_due_with_a_maintainer_label_waits_on_the_contributor() -> None:
    """The #980 / #1018 shape: a maintainer asked for changes; the label, if any, does not change who must act."""
    row = _row_html("FOLLOW_UP_DUE", "maintainer", ["status:maintainer-investigation"], lang="ms")
    assert "Menunggu: penyumbang" in row and "Menunggu: penyelenggara" not in row
    assert "Label: status:maintainer-investigation" in row


def test_no_label_no_label_chip() -> None:
    assert "Label:" not in _row_html("FOLLOW_UP_DUE", "maintainer", [])


def test_frozen_result_waits_on_whoever_its_action_names() -> None:
    doc = json.loads((ROOT / load("pages")["results_file"]).read_text(encoding="utf-8"))
    rows = [r for r in doc["items"] if r["action"] in MEANING]
    assert rows
    wrong = [(r["number"], r["action"], r["waiting_on"]) for r in rows if r["waiting_on"] != MEANING[r["action"]]]
    assert wrong == []
