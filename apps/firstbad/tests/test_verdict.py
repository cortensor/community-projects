from firstbad.verdict import Status, classify, last_exception

TB = 'Traceback (most recent call last):\n  File "t.py", line 1, in <module>\n'


def test_exit_zero_is_ok():
    assert classify("1.0", 0, "fine", "").status is Status.OK


def test_assertion_error_is_bug():
    v = classify("1.0", 1, "", TB + "AssertionError: wrong total")
    assert v.status is Status.BUG
    assert "wrong total" in v.reason


def test_other_exception_cant_run():
    v = classify("1.0", 1, "", TB + "ImportError: cannot import name 'X'")
    assert v.status is Status.CANT_RUN
    assert v.reason.startswith("ImportError")


def test_nonzero_without_traceback_cant_run():
    assert classify("1.0", 3, "", "boom").status is Status.CANT_RUN


def test_symptom_must_match():
    v = classify("1.0", 1, "", TB + "AssertionError: something else", symptom="wrong total")
    assert v.status is Status.CANT_RUN
    assert "not with the reported symptom" in v.reason
    v = classify("1.0", 1, "", TB + "AssertionError: Wrong Total!", symptom="wrong total")
    assert v.status is Status.BUG


def test_dotted_exception_and_message_with_colons():
    assert last_exception(TB + "pkg.errors.ProviderError: a: b") == (
        "pkg.errors.ProviderError",
        "a: b",
    )
    assert last_exception("no traceback here") is None
