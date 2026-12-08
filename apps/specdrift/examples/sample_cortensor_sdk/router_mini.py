"""Sample Cortensor Router Mini SDK (ground-truth Python exports & CLI)."""

from __future__ import annotations

import argparse

__all__ = [
    "RouterClient",
    "submit_inference_task",
    "verify_poi_receipt",
]


class RouterClient:
    """HTTP client for Cortensor Router v1 inference endpoints."""

    def __init__(self, endpoint: str) -> None:
        self.endpoint = endpoint


def submit_inference_task(client: RouterClient, prompt: str) -> dict:
    """Submit a task to a Cortensor session."""
    return {"endpoint": client.endpoint, "prompt": prompt, "status": "queued"}


def verify_poi_receipt(receipt_hash: str) -> bool:
    """Verify a Proof-of-Inference receipt hash (undocumented in README!)."""
    return receipt_hash.startswith("0x") and len(receipt_hash) == 66


def build_cli() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cortensor-mini")
    p.add_argument("--endpoint", required=True)
    p.add_argument("--session-id", default="0")
    p.add_argument("--timeout", type=int, default=30)
    return p
