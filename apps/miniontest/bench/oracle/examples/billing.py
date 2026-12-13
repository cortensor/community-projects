"""ORACLE: examples/billing.py with the seeded defect fixed (used only by scripts/bench.py)."""


def split_bill(total_cents: int, people: int) -> list[int]:
    """Split a bill into `people` shares that add up exactly to total_cents.
    Shares differ by at most one cent, and the extra cents go to the first shares:
    split_bill(1000, 3) == [334, 333, 333]. Raises ValueError if people < 1."""
    if people < 1:
        raise ValueError("people must be at least 1")
    base, extra = divmod(total_cents, people)
    return [base + 1] * extra + [base] * (people - extra)


def tip_cents(subtotal_cents: int, percent: int) -> int:
    """Tip in whole cents, rounded half up: tip_cents(1050, 15) == 158 (157.5 rounds up).
    Raises ValueError if percent is negative."""
    if percent < 0:
        raise ValueError("percent must not be negative")
    return (subtotal_cents * percent + 50) // 100


def format_cents(cents: int) -> str:
    """Format cents as dollars with two decimals and thousands separators.
    Examples: 123456 -> '$1,234.56', 5 -> '$0.05', -5 -> '-$0.05'."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"
