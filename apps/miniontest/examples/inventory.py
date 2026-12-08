"""Small inventory helpers (MinionTest demo target)."""


def normalize_sku(raw: str) -> str:
    """Return the SKU in canonical form: surrounding whitespace removed, letters
    uppercased, and inner spaces replaced by '-'. Example: ' ab 12 ' -> 'AB-12'."""
    return raw.upper().replace(" ", "-")


def needs_reorder(stock: int, reorder_level: int) -> bool:
    """True when stock is at or below the reorder level."""
    return stock <= reorder_level


def restock_quantity(stock: int, target: int) -> int:
    """Units to order to reach target. Never negative: 0 when stock >= target."""
    return max(0, target - stock)
