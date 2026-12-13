"""ORACLE: examples/pricing.py with the seeded defect fixed (used only by scripts/bench.py)."""


def apply_discount(price: float, percent: float) -> float:
    """Return price after a percentage discount. percent must be 0..100."""
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def shipping_cost(subtotal: float) -> float:
    """Free shipping for orders of 100.00 or more, otherwise 9.90."""
    if subtotal >= 100:
        return 0.0
    return 9.90


def order_total(items: list[tuple[float, int]], discount_percent: float = 0) -> float:
    """items = [(unit_price, quantity), ...]. Discount applies before shipping."""
    if any(qty <= 0 for _, qty in items):
        raise ValueError("quantity must be positive")
    subtotal = sum(price * qty for price, qty in items)
    discounted = apply_discount(subtotal, discount_percent)
    return round(discounted + shipping_cost(discounted), 2)
