import contextlib
from datetime import datetime

from openminion.modules.storage.runtime.session_store.turn_leases import RuntimeSessionTurnLeases

from fixwatch.lease import HOLD_S, hold_turns_longer


def test_a_session_turn_outlives_a_slow_model_call():
    seen = {}

    class Backend:  # stops at the first row, which is all this test needs
        def transaction(self):
            return contextlib.nullcontext()

        def query_one(self, *a):
            return None

        def execute_count(self, sql, args):
            seen.update(now=args[4], expires=args[6])
            raise StopIteration
    assert hold_turns_longer() and hold_turns_longer()  # a second call must not wrap twice
    leases = RuntimeSessionTurnLeases(Backend())
    leases._active_row = lambda **kw: None
    try:
        leases.acquire("s", owner="o", request_id="r", ttl_s=60)
    except StopIteration:
        pass
    held = datetime.fromisoformat(seen["expires"]) - datetime.fromisoformat(seen["now"])
    assert held.total_seconds() == HOLD_S
