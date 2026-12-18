"""OpenMinion 0.1.27 holds a session turn for 60 s and renews it only before and after the brain runs, so one model
call longer than that ends the turn with "stale session turn fence". Cortensor Portal calls often take 80 to 250 s.

shortcut: patches an SDK internal (no setting exists in 0.1.27); delete once the SDK renews the lease during a call.
"""
from __future__ import annotations

import functools

HOLD_S = 1800


def hold_turns_longer() -> bool:
    """Raise the lease time of every session turn in this process. False if the SDK no longer has that class."""
    try:
        from openminion.modules.storage.runtime.session_store.turn_leases import RuntimeSessionTurnLeases as Leases
    except ImportError:
        return False
    for name in ("acquire", "renew"):
        original = getattr(Leases, name)
        if hasattr(original, "__wrapped__"):
            continue

        @functools.wraps(original)
        def longer(self, *a, _original=original, ttl_s=60, **kw):
            return _original(self, *a, ttl_s=max(ttl_s, HOLD_S), **kw)
        setattr(Leases, name, longer)
    return True
