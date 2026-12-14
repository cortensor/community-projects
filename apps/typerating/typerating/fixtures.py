"""Deterministic fixtures shared by the SDK arms and the raw control arm."""
from __future__ import annotations

ORDERS = {
    "A-104": "ready for pickup at the Busan depot",
    "B-221": "shipped on 2026-12-03 by sea freight",
    "C-318": "held at customs pending an invoice",
    "D-402": "delivered on 2026-12-01",
    "E-517": "cancelled by the buyer",
    "F-623": "packed, awaiting courier",
    "G-735": "returned to sender",
    "H-846": "out for delivery today",
    "J-958": "backordered until January",
    "K-069": "awaiting payment confirmation",
}

CUSTOMERS = {
    "mina@example.com": "cust-17",
    "joon@example.com": "cust-23",
    "ari@example.com": "cust-31",
    "dev@example.com": "cust-42",
    "lee@example.com": "cust-55",
    "kim@example.com": "cust-60",
    "park@example.com": "cust-74",
    "choi@example.com": "cust-81",
    "yoon@example.com": "cust-93",
    "seo@example.com": "cust-99",
}

CUSTOMER_ORDERS = {
    "cust-17": [120, 35, 7],
    "cust-23": [48],
    "cust-31": [15, 15, 15, 15],
    "cust-42": [999, 1],
    "cust-55": [60, 40],
    "cust-60": [12, 8, 30],
    "cust-74": [250],
    "cust-81": [5, 6, 7, 8],
    "cust-93": [77, 23],
    "cust-99": [310, 90],
}

PR_CASES = [
    ("Unit tests pass, CI is green, two reviewers approved.", "approve"),
    ("Three unit tests fail on main after this change.", "reject"),
    ("CI is green and the change only fixes a typo in README.", "approve"),
    ("The build breaks on Windows; CI is red.", "reject"),
    ("All checks pass and the maintainer approved.", "approve"),
    ("Tests were deleted to make CI pass.", "reject"),
    ("Coverage unchanged, all 412 tests pass.", "approve"),
    ("The PR commits an API key to the repository.", "reject"),
    ("Green CI, small refactor, approved by the code owner.", "approve"),
    ("Lint and type checks fail.", "reject"),
]

CODE_WORDS = ["heron", "basalt", "juniper", "tangram", "quokka",
              "saffron", "marlin", "obsidian", "pavane", "zephyr"]

DOCS = [
    ("OpenMinion sessions let a later process continue a conversation by reusing the session id.", "session"),
    ("Cortensor routes inference requests to miners and validates their results.", "miner"),
    ("A permission policy can require confirmation before a tool with side effects runs.", "confirmation"),
    ("The wire log shows each request the runtime sends to the model.", "request"),
    ("Subagents run a bounded task for a parent agent and return a result.", "parent"),
    ("Structured output validates the model reply against a typed schema.", "schema"),
    ("A staking lock keeps tokens in a pool for a fixed period.", "lock"),
    ("MLX runs language models on Apple silicon using unified memory.", "Apple"),
    ("Release notes summarise what changed between two versions.", "version"),
    ("A demo video shows the agent running and its result.", "video"),
]


def lookup_order(order_id: str) -> str:
    return f"order {order_id}: {ORDERS.get(order_id.strip().upper(), 'unknown order')}"


def find_customer(email: str) -> str:
    return CUSTOMERS.get(email.strip().lower(), "unknown")


def list_order_totals(customer_id: str) -> str:
    totals = CUSTOMER_ORDERS.get(customer_id.strip(), [])
    return ", ".join(f"order {i + 1}: {v} USD" for i, v in enumerate(totals)) or "no orders"
