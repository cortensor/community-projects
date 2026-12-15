import json, pathlib
from spam_sentry.signals import Item, jaccard, report, score, score_all

FIX = pathlib.Path(__file__).parent.parent / "examples" / "synthetic.json"


def items():
    return [Item(**x) for x in json.loads(FIX.read_text(encoding="utf-8"))]


def test_labels_on_fixture():
    v = {x.number: x for x in score_all(items())}
    assert v[101].label == v[102].label == "likely-spam"
    assert any("same as another author" in r for r in v[101].reasons)
    assert v[103].label != "ok" and any("3 items" in r for r in v[103].reasons)
    assert v[106].label == v[107].label == "ok"
    assert v[108].label == "needs-review"


def test_sorted_and_capped():
    out = score_all(items())
    assert [x.score for x in out] == sorted((x.score for x in out), reverse=True)
    assert all(0 <= x.score <= 100 for x in out)


def test_clean_item_has_reason():
    v = score(Item(1, "issue", "Crash on start", "Traceback attached.", "a", 900, 10))
    assert v.label == "ok" and v.reasons == ["no spam signals"]


def test_unknown_age_is_not_penalised():
    assert score(Item(1, "issue", "Question", "How do I set the port?", "a")).score == 0


def test_jaccard():
    assert jaccard("a b c d e f g", "a b c d e f g") == 1.0
    assert jaccard("", "x") == 0.0


def test_report_never_claims_action():
    md = report("o/r", score_all(items()), "summary")
    assert "8 items checked" in md and "Suggestions only" in md
    assert "| [101](https://example.invalid/101)" in md


def test_long_write_up_with_links_is_fine():
    body = ("This change adds a retry budget to the router and documents it. " * 12) + " ".join(f"https://x.example/{i}" for i in range(6))
    assert score(Item(1, "pr", "Add retry budget", body, "a", 400, 5, changed_files=6)).score == 0
