"""A small in-memory stock ledger."""
from __future__ import annotations


class Ledger:
    def __init__(self) -> None:
        self._stock: dict[str, int] = {}
        self._prices: dict[str, list[float]] = {}

    def add(self, sku: str, quantity: int, price: float) -> None:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self._stock[sku] = self._stock.get(sku, 0) + quantity
        self._prices.setdefault(sku, []).append(price)

    def on_hand(self, sku: str) -> int:
        return self._stock.get(sku, 0)

    def average_price(self, sku: str) -> float:
        prices = self._prices.get(sku, [])
        if not prices:
            raise KeyError(sku)
        return sum(prices) / len(prices)

    def skus(self) -> list[str]:
        return sorted(self._stock)
