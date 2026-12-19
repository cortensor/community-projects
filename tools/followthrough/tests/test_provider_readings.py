"""scripts/provider_readings.py: real maintainer-message readings on a preset column, and the LEARNED.md table."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from followthrough import config

ROOT = Path(__file__).resolve().parents[1]
KEYS = {"number", "kind", "expected", "answer", "quoted", "ok", "seconds", "input", "output"}


def _script():
    spec = importlib.util.spec_from_file_location("provider_readings", ROOT / "scripts/provider_readings.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _matrix():
    return config.load("ops")["matrix"]


def _saved():
    return json.loads((ROOT / _matrix()["file"]).read_text(encoding="utf-8"))


REFERENCE = {"as_of": "2026-12-16T06:22:48Z", "threads": [
    {"number": 1, "verdict": {"asks_author": True, "quoted": True}},
    {"number": 2, "verdict": {"asks_author": False, "quoted": False}},
    {"number": 3, "verdict": None}]}
SNAPSHOT = {"threads": [
    {"number": 1, "last_maintainer_message": {"at": "2026-12-04T10:00:00Z", "kind": "review", "text": "x"}},
    {"number": 2, "last_maintainer_message": {"at": "2026-12-17T03:00:00Z", "kind": "comment", "text": "y"}},
    {"number": 3, "last_maintainer_message": {"at": "2026-12-01T00:00:00Z", "kind": "comment", "text": "z"}}]}


def test_pick_takes_the_reference_answer_and_no_text():
    assert _script().pick(SNAPSHOT, REFERENCE, [1]) == [{"number": 1, "kind": "review", "expected": True}]


@pytest.mark.parametrize("number", [2, 3, 4])
def test_pick_refuses_a_newer_message_or_a_missing_answer(number):
    with pytest.raises(ValueError):
        _script().pick(SNAPSHOT, REFERENCE, [number])


@pytest.mark.parametrize(("expected", "verdict", "ok"), [
    (True, SimpleNamespace(asks_author=True, quoted=True), True),
    (True, SimpleNamespace(asks_author=True, quoted=False), False),  # "asks" without a quote is not proved
    (True, SimpleNamespace(asks_author=False, quoted=False), False),
    (False, SimpleNamespace(asks_author=False, quoted=False), True),
    (False, None, False),                                             # no answer, a timeout or a broken reply
])
def test_score(expected, verdict, ok):
    row = _script().score({"number": 9, "kind": "review", "expected": expected}, verdict, 12.34, (100, 20))
    assert row["ok"] is ok and row["seconds"] == 12.3 and set(row) == KEYS


def test_add_runs_appends_and_leaves_the_matrix_alone():
    script = _script()
    report = {"providers": {"p": {"x": 1}}, "columns": {"p": {}}}
    run = {"number": 1, "ok": True, "seconds": 1.0}
    once = script.add_runs(report, "p", [run], {"date": "2026-12-17"})
    twice = script.add_runs(once, "p", [{**run, "ok": False}], {"date": "2026-12-18"})
    assert twice["providers"] == report["providers"] and twice["columns"] == report["columns"]
    assert len(twice["readings"]["p"]["runs"]) == 2 and twice["readings"]["p"]["passed"] == 1
    assert twice["readings"]["p"]["date"] == "2026-12-18" and "readings" not in report


def test_configured_readings_have_reference_answers():
    readings = _matrix()["readings"]
    reference = json.loads((ROOT / readings["reference"]).read_text(encoding="utf-8"))
    answered = {t["number"] for t in reference["threads"] if t.get("verdict")}
    assert set(readings["numbers"]) <= answered
    assert set(_matrix()["blocks_short"]) == set(_matrix()["blocks"])


def test_saved_readings_hold_numbers_and_answers_only():
    readings, name = _matrix()["readings"], _matrix()["readings"]["column"]
    saved = _saved()["readings"][name]
    assert saved["runs"] and {r["number"] for r in saved["runs"]} == set(readings["numbers"])
    assert all(set(r) == KEYS for r in saved["runs"])
    assert saved["passed"] == sum(r["ok"] for r in saved["runs"])


def test_learned_portal_table_is_the_saved_report():
    matrix = _matrix()
    expected = _script().table(_saved(), matrix["readings"]["column"], matrix["blocks_short"],
                               matrix["readings"]["row"])
    assert expected in (ROOT / "LEARNED.md").read_text(encoding="utf-8")


def test_compare_puts_the_rows_the_second_column_ran_beside_the_first():
    def runs(*cells):
        return [{"ok": ok, "seen": seen, "seconds": sec} for ok, seen, sec in cells]

    report = {
        "columns": {"a": {"date": "2026-12-17"}, "b": {"date": "2026-12-19"}},
        "providers": {
            "a": {"tool": {"runs": runs((False, "error TurnTimeoutError", 486))},
                  "plain": {"runs": runs((True, "ok", 100))}},
            "b": {"tool": {"runs": runs((True, "tool called", 12), (False, "error ProviderError HTTP 502", 175))}}},
        "readings": {"a": {"runs": [{"ok": False, "seconds": 484}]},
                     "b": {"runs": [{"ok": True, "seconds": 60}]}},
    }
    report["providers"]["b"]["tool"]["runs"][0]["earlier"] = [{"ok": False, "seen": "x", "seconds": 4}]
    rows = {"tool": "Tool", "plain": "Plain"}
    text = _script().compare(report, "a", "b", rows, "Reading")
    assert text.splitlines()[0].startswith("| What I ran | Fact extraction on, 2026-12-17 | Fact extraction off, 2026-12-19")
    assert text.splitlines()[2:] == [
        "| Tool | 0 of 1 | 1 of 2 | 12, 175 | 1× error ProviderError HTTP 502; 1 earlier refusal(s) run again |",
        "| Reading | 0 of 1 | 1 of 1 | 60 | none |"]


def test_learned_before_after_table_is_the_saved_report():
    matrix = _matrix()
    report = _saved()
    after = "cortensor-portal-facts-off"
    assert matrix["presets"][after]["brain"] == {"auto_fact_extraction": {"enabled": False}}
    expected = _script().compare(report, matrix["readings"]["column"], after, matrix["blocks_short"],
                                 matrix["readings"]["row"])
    assert expected in (ROOT / "LEARNED.md").read_text(encoding="utf-8")
    assert report["columns"][after]["http"]["forced_submit_output"] == 0  # the switch held on every probe request
