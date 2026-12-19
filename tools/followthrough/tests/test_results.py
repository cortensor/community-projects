"""followthrough.results + scripts/results_data.py: the frozen results page (ADR 0030). Every listed thread links to
its thread, the data carries no thread text or user names, and the frozen and daily pages link to each other."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from followthrough import results
from followthrough.config import load

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("results_data", ROOT / "scripts" / "results_data.py")
assert SPEC and SPEC.loader
results_data = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(results_data)

SECRET = "Private words from a thread"
DIGEST = {"schema": 1, "repo": "o/r", "as_of": "2026-12-17T18:33:35Z", "mode": "live", "reader": "model", "threads": 3,
          "counts": {"FOLLOW_UP_DUE": 1, "TAKEOVER_ALLOWED": 0, "MAINTAINER_REPLY_PENDING": 0, "READY_TO_VERIFY": 0,
                     "NO_ACTION": 1},
          "folded_prs": 1, "guard_rejected": 0, "read_failed": 0, "not_read": 0, "stopped": None,
          "items": [
              {"number": 7, "action": "FOLLOW_UP_DUE", "reason": "maintainer_asked", "dates": {"acted_on": "2026-12-03"},
               "release_tag": None, "guard_rejected": False, "source": "pr_activity", "waiting_on": "contributor",
               "pr": None},
              {"number": 8, "action": "FOLLOW_UP_DUE", "reason": "maintainer_asked", "dates": {"acted_on": "2026-12-03"},
               "release_tag": None, "guard_rejected": False, "source": "pr_activity", "waiting_on": "contributor",
               "pr": None, "folded_into": 7},
              {"number": 9, "action": "NO_ACTION", "reason": "nothing_pending", "dates": {}, "release_tag": None,
               "guard_rejected": False, "source": "label", "waiting_on": "maintainer", "pr": None}]}
METRICS = {"started_at": "2026-12-17T18:33:35Z", "seconds": 264, "usd": 0.03688, "http": {"requests": 976, "non_get": 0},
           "coverage": {"open_threads": 3, "covered": 3, "share": 1.0,
                        "parts": {"new_readings": 1, "decided_by_label": 1, "decided_by_pr_activity": 1, "not_read": 0}}}
SNAPSHOT = {"repo": "o/r", "taken_at": "2026-12-17T18:33:00Z", "threads": [
    {"number": 7, "is_pr": False, "title": SECRET, "body": SECRET, "author": {"login": "octo-login-x"},
     "labels": ["bug", "status:contributor-in-progress"], "comments": [{"body": SECRET}]},
    {"number": 8, "is_pr": True, "title": SECRET, "labels": [], "author": {"login": "octo-login-x"}},
    {"number": 9, "is_pr": False, "title": SECRET, "labels": ["status:maintainer-investigation", "area:x"]}]}


def _doc() -> dict:
    return results.document(DIGEST, METRICS, SNAPSHOT, "status:")


def _page(frozen: bool = True, lang: str = "en") -> str:
    cfg = load("pages")
    return results.render(_doc(), lang, cfg, frozen=frozen, logo_svg=results.logo(ROOT / cfg["landing"]["logo"]),
                          list_actions=load("policy")["digest"]["list_actions"], data_url="https://example.test/d.json")


def test_document_keeps_numbers_kinds_and_status_labels_only() -> None:
    doc = _doc()
    rows = {r["number"]: r for r in doc["items"]}
    assert set(rows) == {7, 9}  # the folded pull request is not its own line
    assert rows[7]["kind"] == "issue" and rows[7]["status_labels"] == ["status:contributor-in-progress"]
    assert rows[7]["with_prs"] == [8]
    assert rows[9]["status_labels"] == ["status:maintainer-investigation"]  # area labels are not status labels
    text = json.dumps(doc)
    assert SECRET not in text and "octo-login-x" not in text and '"bug"' not in text


@pytest.mark.parametrize("key", sorted(results.FORBIDDEN_KEYS))
def test_forbidden_keys_are_refused_at_any_depth(key: str) -> None:
    with pytest.raises(ValueError):
        results.assert_clean({"items": [{"number": 1, "dates": {key: "x"}}]})


def test_without_a_snapshot_kind_and_labels_are_unknown() -> None:
    doc = results.document(DIGEST, METRICS, None, "status:")
    assert all(r["kind"] is None and r["status_labels"] is None for r in doc["items"])


def test_every_listed_thread_number_is_a_link_to_its_thread() -> None:
    html = _page()
    cfg = load("pages")
    for number, path in ((7, cfg["thread_paths"]["issue"]), (9, cfg["thread_paths"]["issue"]),
                         (8, cfg["thread_paths"]["pr"])):
        url = cfg["thread_url"].format(repo="o/r", path=path, number=number)
        assert f'<a href="{url}" rel="noopener">#{number}</a>' in html
    assert SECRET not in html and "octo-login-x" not in html
    assert 'datetime="2026-12-17T18:33:35Z"' in html
    assert "status:contributor-in-progress" in html
    for href, tag in re.findall(r'(<a href="(https://[^"]*)"[^>]*>)', html):
        if not tag.startswith(cfg["site_url"]):  # every link that leaves the site
            assert 'rel="noopener"' in href


def test_frozen_and_daily_pages_link_to_each_other() -> None:
    cfg = load("pages")
    for lang in cfg["results_paths"]:
        assert f'href="{cfg["site_url"] + cfg["latest_paths"][lang]}"' in _page(True, lang)
        assert f'href="{cfg["site_url"] + cfg["results_paths"][lang]}"' in _page(False, lang)


def test_no_action_is_folded_and_listed_actions_are_open() -> None:
    html = _page()
    assert re.search(r'id="no_action">\s*<details>', html)
    assert re.search(r'id="follow_up_due">\s*<h2>', html)


def test_results_data_needs_the_snapshot_the_sweep_read(tmp_path: Path) -> None:
    (tmp_path / "digest.json").write_text(json.dumps(DIGEST), encoding="utf-8")
    (tmp_path / "metrics.json").write_text(json.dumps(METRICS), encoding="utf-8")
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps({**SNAPSHOT, "threads": SNAPSHOT["threads"][:1]}), encoding="utf-8")
    with pytest.raises(ValueError, match="not in the snapshot"):
        results_data.build(tmp_path, snap)
    snap.write_text(json.dumps({**SNAPSHOT, "repo": "x/y"}), encoding="utf-8")
    with pytest.raises(ValueError, match="snapshot is of"):
        results_data.build(tmp_path, snap)
    snap.write_text(json.dumps(SNAPSHOT), encoding="utf-8")
    out = tmp_path / "out.json"
    assert results_data.main([str(tmp_path), str(snap), str(out)]) == 0
    assert SECRET not in out.read_text(encoding="utf-8")


def test_published_results_file_is_clean_and_complete() -> None:
    cfg = load("pages")
    doc = json.loads((ROOT / cfg["results_file"]).read_text(encoding="utf-8"))
    results.assert_clean(doc)
    assert doc["mode"] == "live"
    assert sum(doc["counts"].values()) == len(doc["items"])
    assert all(r["kind"] in ("issue", "pr") and isinstance(r["status_labels"], list) for r in doc["items"])
    assert all(label.startswith(load("policy")["labels"]["status_prefix"])
               for r in doc["items"] for label in r["status_labels"])


def test_judges_guide_and_readmes_link_the_frozen_result() -> None:
    cfg = load("pages")
    for name, lang in (("JUDGES.md", "en"), ("README.md", "en"), ("README.ms.md", "ms")):
        assert cfg["site_url"] + cfg["results_paths"][lang] in (ROOT / name).read_text(encoding="utf-8"), name


def test_results_file_is_named_by_the_utc_date_of_its_sweep() -> None:
    cfg = load("pages")
    doc = json.loads((ROOT / cfg["results_file"]).read_text(encoding="utf-8"))
    assert Path(cfg["results_file"]).stem.endswith(doc["as_of"][:10])


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_every_thread_number_in_the_page_text_is_inside_a_link(lang: str) -> None:
    doc = _doc()
    row = next(r for r in doc["items"] if r["number"] == 7)
    row["pr"], row["with_prs"] = 10, [10, 11]  # the reason line names #10, the facts line names #11
    cfg = load("pages")
    html = results.render(doc, lang, cfg, frozen=True, logo_svg=results.logo(ROOT / cfg["landing"]["logo"]),
                          list_actions=load("policy")["digest"]["list_actions"], data_url="https://example.test/d.json")
    text = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.DOTALL)
    linked = re.findall(r"<a\b[^>]*>(.*?)</a>", text, flags=re.DOTALL)
    bare = re.sub(r"<[^>]+>", "", re.sub(r"<a\b[^>]*>.*?</a>", "", text, flags=re.DOTALL))
    assert re.findall(r"#\d+", bare) == []
    pr_url = cfg["thread_url"].format(repo="o/r", path=cfg["thread_paths"]["pr"], number=10)
    assert f'<a href="{pr_url}" rel="noopener">#10</a>' in html
    assert "#10" in linked and "#11" in linked
