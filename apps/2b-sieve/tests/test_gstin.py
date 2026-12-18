from two_b_sieve.gstin import is_valid_gstin, make_gstin, normalise_invoice_number


def test_known_valid_gstin():
    assert is_valid_gstin("27AAACR5055K1Z7")
    assert is_valid_gstin("29AACCK7788R1ZA")


def test_bad_check_digit_is_rejected():
    assert not is_valid_gstin("27AAACR5055K1Z8")
    assert not is_valid_gstin("27AAACR5055K1Z")


def test_generated_gstin_has_valid_check_digit():
    value = make_gstin("27", "SURYA1234F")
    assert len(value) == 15
    assert is_valid_gstin(value)


def test_invoice_normalisation_keeps_digits_and_removes_punctuation():
    assert normalise_invoice_number("inv/26-27/0042") == "INV26270042"
    assert normalise_invoice_number("INV 26 27 0042") == "INV26270042"
    assert normalise_invoice_number("42") != normalise_invoice_number("0042")
