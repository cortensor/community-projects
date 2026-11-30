from src.cart import checkout


def test_checkout():
    assert checkout([(2, 3)]) == 6
