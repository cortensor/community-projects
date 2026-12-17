import json

import pytest

from fixwatch import checklist


def _row(n, overall, *statuses):
    return {"issue": n, "title": f"t|{n}", "checklist_source": "u", "check": f"checks/{n}.py", "check_tests": "x",
            "items": [{"item": f"i{k}", "status": s, "note": "n"} for k, s in enumerate(statuses)], "overall": overall}


def test_render_counts_and_escapes(tmp_path):
    for r in (_row(5, "partial", "covered", "gap"), _row(3, "covered", "covered")):
        (tmp_path / f"{r['issue']}.json").write_text(json.dumps(r))
    text = checklist.render(checklist.load(tmp_path))
    assert "Overall: 1 covered, 1 partial, 0 gap, 0 hold." in text
    assert "Checklist items: 3. 2 covered, 0 partial, 1 gap, 0 hold." in text
    assert text.index("## #3") < text.index("## #5")  # sorted by issue
    assert "t\\|5" in text  # pipes escaped in table cells


def test_overall_covered_needs_every_item_covered(tmp_path):
    (tmp_path / "7.json").write_text(json.dumps(_row(7, "covered", "covered", "gap")))
    with pytest.raises(ValueError):
        checklist.load(tmp_path)
