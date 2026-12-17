#!/usr/bin/env python3
"""Minimal repro #1: CortensorProviderConfig env overrides in OpenMinion 0.1.

Demonstrates how CORTENSOR_API_URL, CORTENSOR_SESSION_ID, and
CORTENSOR_MAX_TOKENS resolve cleanly via resolve_cortensor_runtime_config(),
while invalid non-positive integers silently fall back to defaults without
emitting a diagnostic warning.
"""

from __future__ import annotations

from openminion.base.config import OpenMinionConfig
from openminion.modules.llm.providers.cortensor.config import resolve_cortensor_runtime_config


def main() -> None:
    cfg = OpenMinionConfig.from_dict({"agents": {"default": {"provider": "cortensor"}}})
    resolved_ok = resolve_cortensor_runtime_config(
        cfg,
        env={
            "CORTENSOR_API_URL": "https://router.example.invalid/api/v2/completions",
            "CORTENSOR_SESSION_ID": "42",
            "CORTENSOR_MAX_TOKENS": "2048",
        },
    )
    resolved_bad = resolve_cortensor_runtime_config(
        cfg,
        env={
            "CORTENSOR_SESSION_ID": "0",
            "CORTENSOR_MAX_TOKENS": "-5",
        },
    )
    print("Valid override:", resolved_ok.base_url, resolved_ok.session_id, resolved_ok.max_tokens)
    print("Silent fallback on invalid <=0:", resolved_bad.session_id, resolved_bad.max_tokens)


if __name__ == "__main__":
    main()
