"""Follow-up drafts next to the frozen result (ADR 0035): the tracked file matches the result, the page folds one
draft under every action row, and nothing in a draft names or quotes anyone."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from followthrough import config, drafts_page, results

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_pages

CFG = config.load("pages")
RESULTS = json.loads((ROOT / CFG["results_file"]).read_text(encoding="utf-8"))
DRAFTS = json.loads((ROOT / CFG["results_drafts_file"]).read_text(encoding="utf-8"))
ACTIONS = CFG["results_draft_actions"]


def _wanted() -> set[int]:
    return {int(row["number"]) for row in RESULTS["items"] if row["action"] in ACTIONS}


def test_drafts_file_has_one_draft_for_every_action_row_and_nothing_else() -> None:
    assert set(DRAFTS) == {"as_of", "snapshot", "model", "usd", "drafts"}
    numbers = [int(d["number"]) for d in DRAFTS["drafts"]]
    assert len(numbers) == len(set(numbers)) == len(_wanted())
    assert set(numbers) == _wanted()
    assert drafts_page.problems(RESULTS, DRAFTS, ACTIONS) == []


def test_drafts_carry_no_mention_and_only_our_own_keys() -> None:
    for item in DRAFTS["drafts"]:
        assert set(item) == {"number", "action", "text"}
        assert item["text"].strip() and "@" not in item["text"]
        row = next(r for r in RESULTS["items"] if r["number"] == item["number"])
        assert item["action"] == row["action"]
        for value in row["dates"].values():  # the drafter must state every computed date verbatim
            assert value in item["text"]


def test_drafts_are_for_the_same_sweep_and_cost_is_recorded() -> None:
    assert DRAFTS["as_of"] == RESULTS["as_of"]
    assert DRAFTS["model"] == config.load("models")["profiles"]["drafter"]["model"]
    assert 0 < float(DRAFTS["usd"]) <= config.load("budget")["usd_max_per_sweep"]


@pytest.mark.parametrize("change, problem", [
    (lambda d: d["drafts"].pop(), "missing:"),
    (lambda d: d["drafts"].append({"number": 1, "action": "NO_ACTION", "text": "x"}), "extra:1"),
    (lambda d: d["drafts"][0].update(text="Thanks @someone"), "mention:"),
    (lambda d: d["drafts"][0].update(text="  "), "empty:"),
    (lambda d: d["drafts"][0].update(body="quoted"), "keys:0"),
    (lambda d: d.update(as_of="2026-01-01T00:00:00Z"), "as_of"),
])
def test_problems_names_what_is_wrong(change, problem: str) -> None:
    changed = json.loads(json.dumps(DRAFTS))
    change(changed)
    assert any(p.startswith(problem) for p in drafts_page.problems(RESULTS, changed, ACTIONS))


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_frozen_page_folds_one_draft_under_every_action_row(tmp_path: Path, lang: str) -> None:
    build_pages.write_results(CFG, tmp_path)
    html = (tmp_path / CFG["results_paths"][lang] / "index.html").read_text(encoding="utf-8")
    assert html.count('<details class="draft">') == len(_wanted())
    assert html.count(config.t("results.draft_summary", lang)) == len(_wanted())
    assert html.count('<blockquote class="draft-text" lang="en">') == len(_wanted())


def test_page_without_drafts_shows_none() -> None:
    html = results.render(RESULTS, "en", CFG, frozen=True, logo_svg="", list_actions=["FOLLOW_UP_DUE"])
    assert 'class="draft"' not in html


def test_draft_text_is_escaped() -> None:
    assert "&lt;b&gt;" in drafts_page.block("<b>hi</b>", "en")


def test_a_draft_file_that_does_not_match_stops_the_build(tmp_path: Path) -> None:
    bad = json.loads(json.dumps(DRAFTS))
    bad["drafts"].pop()
    (tmp_path / CFG["results_file"]).parent.mkdir(parents=True)
    (tmp_path / CFG["results_file"]).write_text(json.dumps(RESULTS), encoding="utf-8")
    (tmp_path / CFG["results_drafts_file"]).write_text(json.dumps(bad), encoding="utf-8")
    (tmp_path / "brand").mkdir()
    (tmp_path / CFG["landing"]["logo"]).write_text((ROOT / CFG["landing"]["logo"]).read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="does not match"):
        build_pages.write_results(CFG, tmp_path / "site", root=tmp_path)
