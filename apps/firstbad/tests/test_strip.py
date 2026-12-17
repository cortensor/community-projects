from firstbad.strip import plain_strip
from firstbad.verdict import Status, Verdict


def test_strip_marks_and_symbols():
    rel = ["1.0", "1.1", "1.2", "1.3"]
    ver = {
        "1.0": Verdict("1.0", Status.CANT_RUN, ""),
        "1.1": Verdict("1.1", Status.BUG, ""),
        "1.3": Verdict("1.3", Status.OK, ""),
    }
    text = plain_strip(rel, ver, {"1.3": "fixed in"})
    lines = text.splitlines()
    assert lines[0].startswith("1.0") and lines[0].endswith("1.3")
    assert lines[1].split() == ["?", "x", "."]
    assert "^" in lines[2] and "fixed in 1.3" in lines[3]
    assert "couldn't run" in lines[-1]
