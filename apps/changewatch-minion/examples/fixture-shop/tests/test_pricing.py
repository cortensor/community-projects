from src.pricing import total


def test_total_keeps_cents():
    assert total(1.005, 2) == 2.01
