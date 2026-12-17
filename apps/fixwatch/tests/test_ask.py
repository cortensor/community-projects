from fixwatch.ask import answer_line


def test_answer_line_finds_and_normalises_the_issue_line():
    reply = "Here you go:\n* #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11\n"
    assert answer_line(reply, 384) == "- #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11"
    assert answer_line("openminion: - #384: first wheel 0.1.12", 384) == "- #384: first wheel 0.1.12"
    assert answer_line("#3840: x", 384) == ""
    assert answer_line("no answer", 384) == ""
